using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Npgsql;
using NpgsqlTypes;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Documents.Contracts;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Modules.Timeline.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Documents.Acompanhar;

/// <summary>
/// Acompanhamento do motor (desenho, seção 7.3). Pega os documentos vencidos com FOR UPDATE SKIP LOCKED
/// (várias instâncias dividem o trabalho), consulta fora de transação, valida a resposta e grava páginas, cabeçalho
/// e leituras numa transação por documento. Sem mudança, o intervalo dobra até 60 s; com mudança, volta a 2 s.
/// </summary>
public sealed class IngestionPoller(Func<AppDbContext> createContext, IIngestionClient client, TimeProvider clock)
{
    private const int MinInterval = 2;
    private const int MaxInterval = 60;

    public async Task<int> PollOnceAsync(int batchSize, CancellationToken ct)
    {
        var now = clock.GetUtcNow();
        var due = await ClaimAsync(batchSize, now, ct);
        foreach (var doc in due)
        {
            // A consulta HTTP fica fora de qualquer transação: nada de trava do banco nem da cadeia do registro
            // segurada enquanto o motor responde.
            IngestionQuery? query = null;
            var answered = true;
            try
            {
                query = await client.QueryAsync(doc.Protocol, ct);
            }
            catch (Exception e) when (e is HttpRequestException or JsonException
                || (e is TaskCanceledException && !ct.IsCancellationRequested))
            {
                answered = false;
            }

            await ApplyAsync(doc, answered, query, now, ct);
        }

        return due.Count;
    }

    private sealed record Due(Guid Id, Guid Child, string Protocol, DocumentStatus Status, string ModuleState, int Interval);

    /// <summary>
    /// Reserva o lote numa transação curta: FOR UPDATE SKIP LOCKED e next_poll_at empurrado por 60 s, para outra
    /// instância não pegar o mesmo documento enquanto a consulta roda. O ApplyAsync grava o próximo horário de verdade.
    /// </summary>
    private async Task<List<Due>> ClaimAsync(int batchSize, DateTimeOffset now, CancellationToken ct)
    {
        await using var db = createContext();
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        var due = new List<Due>();
        await using (var select = await db.CommandAsync("""
            select id, child_id, ingestion_protocol, status, module_state, poll_interval_s from documents.documents
            where status in ('recebido', 'limpando', 'aguardando_leitura', 'lendo') and next_poll_at <= @now
            order by next_poll_at limit @n for update skip locked
            """, ct))
        {
            select.Parameters.AddWithValue("now", now);
            select.Parameters.AddWithValue("n", batchSize);
            await using var reader = await select.ExecuteReaderAsync(ct);
            while (await reader.ReadAsync(ct))
            {
                due.Add(new Due(reader.GetGuid(0), reader.GetGuid(1), reader.GetString(2), DocumentStatuses.Parse(reader.GetString(3)),
                    reader.GetString(4), reader.GetInt32(5)));
            }
        }

        if (due.Count > 0)
        {
            await using var lease = await db.CommandAsync("update documents.documents set next_poll_at = @lease where id = any(@ids)", ct);
            lease.Parameters.AddWithValue("lease", now.AddSeconds(MaxInterval));
            lease.Parameters.AddWithValue("ids", due.Select(d => d.Id).ToArray());
            await lease.ExecuteNonQueryAsync(ct);
        }

        await tx.CommitAsync(ct);
        return due;
    }

    /// <summary>Uma transação por documento: um documento com problema não desfaz nem segura os outros do lote.</summary>
    private async Task ApplyAsync(Due doc, bool answered, IngestionQuery? query, DateTimeOffset now, CancellationToken ct)
    {
        await using var db = createContext();
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        await using (var relock = await db.CommandAsync(
            "select 1 from documents.documents where id = @id and status = @s and module_state = @m for update", ct))
        {
            relock.Parameters.AddWithValue("id", doc.Id);
            relock.Parameters.AddWithValue("s", DocumentStatuses.Code(doc.Status));
            relock.Parameters.AddWithValue("m", doc.ModuleState);
            if (await relock.ExecuteScalarAsync(ct) is null)
            {
                return; // outro processo já mudou o documento desde a reserva
            }
        }

        var audit = AuditLogs.For(db, clock);
        if (answered && query is null)
        {
            await SetStateAsync(db, doc.Id, DocumentStatus.IndisponivelNoMotor, "desconhecido", null, null, ct);
            await audit.RecordAsync(new AuditEntry(null, new ChildId(doc.Child), "documento.indisponivel_no_motor",
                doc.Id.ToString(), AuditResult.Falhou), ct);
            await tx.CommitAsync(ct);
            return;
        }

        if (!answered || !IngestionQueryValidator.IsValid(query!) || query!.Protocolo != doc.Protocol)
        {
            await ScheduleAsync(db, doc.Id, Backoff(doc.Interval), now, ct);
            await audit.RecordAsync(new AuditEntry(null, null, "motor.resposta_invalida", doc.Id.ToString(), AuditResult.Falhou), ct);
            await tx.CommitAsync(ct);
            return;
        }

        var target = DocumentStateMachine.FromModule(query);
        var status = DocumentStateMachine.CanMove(doc.Status, target) ? target : doc.Status;
        var changed = status != doc.Status | query.Estado != doc.ModuleState;
        if (query.Paginas is not null)
        {
            changed |= await SavePagesAsync(db, doc.Id, query, ct) > 0;
        }

        if (query.Documento is not null)
        {
            await SaveHeaderAsync(db, doc.Id, query.Documento, ct);
        }

        // Páginas podem ser confirmadas enquanto o motor ainda lê: se já não resta página pronta sem confirmação,
        // o documento vai direto a conferido.
        if (status == DocumentStatus.AguardandoConferencia && await AllReadyPagesConfirmedAsync(db, doc.Id, ct))
        {
            status = DocumentStatus.Conferido;
        }

        var final = query.Estado is "pronto" or "recusado";
        await SetStateAsync(db, doc.Id, status, query.Estado, query.Recusa, query, ct);
        if (final)
        {
            await ScheduleAsync(db, doc.Id, doc.Interval, null, ct);
        }
        else
        {
            await ScheduleAsync(db, doc.Id, changed ? MinInterval : Backoff(doc.Interval), now, ct);
        }

        if (status != doc.Status)
        {
            await audit.RecordAsync(new AuditEntry(null, new ChildId(doc.Child), "documento." + DocumentStatuses.Code(status),
                doc.Id.ToString(), AuditResult.Permitido), ct);
        }

        // Conferido por aqui (todas as páginas prontas já confirmadas): nasce a entrada da linha do tempo, como na API.
        if (status == DocumentStatus.Conferido && doc.Status != DocumentStatus.Conferido)
        {
            Guid uploader;
            bool hasResults;
            await using (var cmd = await db.CommandAsync("""
                select d.uploaded_by, exists (select 1 from exams.results r where r.document_id = d.id)
                from documents.documents d where d.id = @d
                """, ct))
            {
                cmd.Parameters.AddWithValue("d", doc.Id);
                await using var r = await cmd.ExecuteReaderAsync(ct);
                await r.ReadAsync(ct);
                (uploader, hasResults) = (r.GetGuid(0), r.GetBoolean(1));
            }

            await Timelines.For(db, clock).RecordConferidoAsync(new ChildId(doc.Child), doc.Id, new UserId(uploader), hasResults, ct);
        }

        await tx.CommitAsync(ct);
    }

    private static async Task<bool> AllReadyPagesConfirmedAsync(AppDbContext db, Guid id, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("""
            select not exists (select 1 from documents.pages
                               where document_id = @d and module_state = 'pronta' and confirmed_at is null)
            """, ct);
        cmd.Parameters.AddWithValue("d", id);
        return (bool)(await cmd.ExecuteScalarAsync(ct))!;
    }

    private static int Backoff(int interval) => Math.Min(interval * 2, MaxInterval);

    private static async Task ScheduleAsync(AppDbContext db, Guid id, int interval, DateTimeOffset? from, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync(
            "update documents.documents set poll_interval_s = @i, next_poll_at = @next where id = @id", ct);
        cmd.Parameters.AddWithValue("i", interval);
        cmd.Parameters.AddWithValue("next", from is null ? DBNull.Value : from.Value.AddSeconds(interval));
        cmd.Parameters.AddWithValue("id", id);
        await cmd.ExecuteNonQueryAsync(ct);
    }

    private async Task SetStateAsync(AppDbContext db, Guid id, DocumentStatus status, string moduleState, string? recusa,
        IngestionQuery? query, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("""
            update documents.documents
            set status = @s, module_state = @m, recusa = coalesce(@r, recusa), pages = coalesce(@p, pages),
                versions = coalesce(@v, versions), updated_at = @now,
                next_poll_at = case when @s in ('indisponivel_no_motor') then null else next_poll_at end
            where id = @id
            """, ct);
        cmd.Parameters.AddWithValue("s", DocumentStatuses.Code(status));
        cmd.Parameters.AddWithValue("m", moduleState);
        cmd.Parameters.AddWithValue("r", (object?)recusa ?? DBNull.Value);
        cmd.Parameters.AddWithValue("p", (object?)query?.Documento?.Paginas ?? DBNull.Value);
        cmd.Parameters.Add(new NpgsqlParameter("v", NpgsqlDbType.Jsonb)
        {
            Value = query is null ? DBNull.Value : JsonSerializer.Serialize(query.Versoes),
        });
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        cmd.Parameters.AddWithValue("id", id);
        await cmd.ExecuteNonQueryAsync(ct);
    }

    /// <summary>Grava o estado de cada página e as leituras das páginas prontas. Devolve quantas linhas mudaram.</summary>
    private static async Task<int> SavePagesAsync(AppDbContext db, Guid id, IngestionQuery query, CancellationToken ct)
    {
        var changed = 0;
        foreach (var page in query.Paginas!)
        {
            await using (var upsert = await db.CommandAsync("""
                insert into documents.pages (document_id, number, module_state, straightened)
                values (@d, @n, @m, @e)
                on conflict (document_id, number) do update set module_state = excluded.module_state, straightened = excluded.straightened
                where documents.pages.module_state is distinct from excluded.module_state
                """, ct))
            {
                upsert.Parameters.AddWithValue("d", id);
                upsert.Parameters.AddWithValue("n", page.Numero);
                upsert.Parameters.AddWithValue("m", page.Estado);
                upsert.Parameters.AddWithValue("e", page.Endireitada);
                changed += await upsert.ExecuteNonQueryAsync(ct);
            }

            if (page.Estado != "pronta")
            {
                continue;
            }

            foreach (var item in page.Itens)
            {
                await using var insert = await db.CommandAsync("""
                    insert into exams.readings (id, document_id, page, ordem, printed, exam_code, value, unit, std_value, std_unit,
                                                situation, reasons, adjustments, versions, created_at)
                    values (@id, @d, @p, @o, @printed, @code, @v, @u, @sv, @su, @s, @reasons, @adj, @versions, now())
                    on conflict (document_id, page, ordem) do nothing
                    """, ct);
                insert.Parameters.AddWithValue("id", Guid.CreateVersion7());
                insert.Parameters.AddWithValue("d", id);
                insert.Parameters.AddWithValue("p", page.Numero);
                insert.Parameters.AddWithValue("o", item.Ordem);
                insert.Parameters.Add(new NpgsqlParameter("printed", NpgsqlDbType.Jsonb) { Value = JsonSerializer.Serialize(item.Impresso, PrintedJson) });
                insert.Parameters.AddWithValue("code", (object?)item.ExameId ?? DBNull.Value);
                insert.Parameters.AddWithValue("v", (object?)item.Valor ?? DBNull.Value);
                insert.Parameters.AddWithValue("u", (object?)item.Unidade ?? DBNull.Value);
                insert.Parameters.AddWithValue("sv", (object?)item.ValorPadrao ?? DBNull.Value);
                insert.Parameters.AddWithValue("su", (object?)item.UnidadePadrao ?? DBNull.Value);
                insert.Parameters.AddWithValue("s", item.Situacao);
                insert.Parameters.AddWithValue("reasons", item.Motivos.ToArray());
                insert.Parameters.AddWithValue("adj", item.Ajustes.ToArray());
                insert.Parameters.Add(new NpgsqlParameter("versions", NpgsqlDbType.Jsonb) { Value = JsonSerializer.Serialize(query.Versoes) });
                changed += await insert.ExecuteNonQueryAsync(ct);
            }
        }

        return changed;
    }

    private static async Task SaveHeaderAsync(AppDbContext db, Guid id, IngestionDocument header, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("""
            insert into documents.headers (document_id, lab_name, printed_patient, collected_at, collected_situation,
                                           collected_reasons, released_at)
            values (@d, @lab, @pat, @col, @sit, @reasons, @rel)
            on conflict (document_id) do update set lab_name = excluded.lab_name, printed_patient = excluded.printed_patient,
                collected_at = excluded.collected_at, collected_situation = excluded.collected_situation,
                collected_reasons = excluded.collected_reasons, released_at = excluded.released_at
            """, ct);
        cmd.Parameters.AddWithValue("d", id);
        cmd.Parameters.AddWithValue("lab", (object?)header.Laboratorio ?? DBNull.Value);
        cmd.Parameters.AddWithValue("pat", (object?)header.Paciente ?? DBNull.Value);
        cmd.Parameters.AddWithValue("col", (object?)header.DataColeta?.Valor ?? DBNull.Value);
        cmd.Parameters.AddWithValue("sit", (object?)header.DataColeta?.Situacao ?? DBNull.Value);
        cmd.Parameters.AddWithValue("reasons", header.DataColeta?.Motivos.ToArray() ?? []);
        cmd.Parameters.AddWithValue("rel", (object?)header.DataLiberacao ?? DBNull.Value);
        await cmd.ExecuteNonQueryAsync(ct);
    }

    private static readonly JsonSerializerOptions PrintedJson = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };
}
