using System.Globalization;
using Microsoft.AspNetCore.Http;
using NpgsqlTypes;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Documents.Contracts;
using Microsoft.Extensions.Configuration;
using Sanduleak.Core.Modules.Exams.Decidir;
using Sanduleak.Core.Modules.Exams.Leituras;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Modules.Timeline.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Exams.ConfirmarPagina;

public sealed record ConfirmarRequest(string? DataColeta);

/// <summary>
/// POST /documents/{documentId}/pages/{n}/confirm (v3, seção 11). Nunca há "confirmar tudo" que passe por cima de
/// item a confirmar: sem decisão em cada um, 409. Grava em exams.results só por inserção, com autoria e versões.
/// A página é reservada antes de gravar: um segundo clique ao mesmo tempo dá 409 e não duplica nada.
/// </summary>
public static class ConfirmarPagina
{
    public static async Task<IResult> Handle(
        Guid documentId, int n, ConfirmarRequest body, HttpContext http, AppDbContext db, ICatalogCache catalog,
        ITimeline timeline, IConfiguration config, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(timeline);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        var now = clock.GetUtcNow();

        Guid child;
        Guid uploader;
        string versions;
        string? lab;
        DateOnly? collected;
        string? pageState;
        bool confirmed;
        string status;
        string? catalogVersion;
        await using (var cmd = await db.CommandAsync($"""
            select d.child_id, d.uploaded_by, d.versions::text, h.lab_name,
                   case when h.collected_situation = 'aceitar' then h.collected_at end,
                   p.module_state, p.confirmed_at is not null, d.status,
                   {FamilyValidation.ValidatedByUserSql}, {FamilyValidation.NotValidatedSql}, d.versions->>'catalogo'
            from documents.documents d
            left join documents.headers h on h.document_id = d.id
            left join documents.pages p on p.document_id = d.id and p.number = @n
            where d.id = @d
            """, ct))
        {
            cmd.Parameters.AddWithValue("d", documentId);
            cmd.Parameters.AddWithValue("n", n);
            cmd.Parameters.AddWithValue("u", user.Value);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct) || !DecidirLeitura.CanConfirm(http, r.GetGuid(1), user, r.GetBoolean(8))
                || (FamilyValidation.Required(config) && r.GetBoolean(9)))
            {
                return Problems.NotFound();
            }

            child = r.GetGuid(0);
            uploader = r.GetGuid(1);
            versions = r.GetString(2);
            lab = r.IsDBNull(3) ? null : r.GetString(3);
            collected = r.IsDBNull(4) ? null : DateOnly.FromDateTime(r.GetDateTime(4));
            pageState = r.IsDBNull(5) ? null : r.GetString(5);
            confirmed = !r.IsDBNull(6) && r.GetBoolean(6);
            status = r.GetString(7);
            catalogVersion = r.IsDBNull(10) ? null : r.GetString(10);
        }

        if (pageState != "pronta")
        {
            return Problems.NotFound();
        }

        if (confirmed)
        {
            return AlreadyConfirmed();
        }

        // Documento que saiu da conferência (prazo do revogado vencido, D69), ou foi descartado, não recebe mais confirmação.
        if (status is "nao_confirmado" or "descartado")
        {
            return Problems.NotFound();
        }

        await using (var pending = await db.CommandAsync("""
            select count(*) from exams.readings r left join exams.decisions x on x.reading_id = r.id
            where r.document_id = @d and r.page = @n and r.situation = 'confirmar' and x.reading_id is null
            """, ct))
        {
            pending.Parameters.AddWithValue("d", documentId);
            pending.Parameters.AddWithValue("n", n);
            if ((long)(await pending.ExecuteScalarAsync(ct))! > 0)
            {
                return Problems.Of(StatusCodes.Status409Conflict, "decisoes_pendentes", "Decida cada item marcado para conferir antes de confirmar.");
            }
        }

        if (collected is null)
        {
            if (!DateOnly.TryParseExact(body.DataColeta, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var informed)
                || informed > DateOnly.FromDateTime(now.UtcDateTime))
            {
                return Problems.Of(StatusCodes.Status400BadRequest, "data_coleta_obrigatoria", "Informe a data da coleta do laudo.");
            }

            collected = informed;
        }

        // Reserva a página: só um pedido passa daqui (a linha fica travada até o fim da transação).
        await using (var claim = await db.CommandAsync("""
            update documents.pages set confirmed_by = @u, confirmed_at = @now
            where document_id = @d and number = @n and confirmed_at is null
            """, ct))
        {
            claim.Parameters.AddWithValue("u", user.Value);
            claim.Parameters.AddWithValue("now", now);
            claim.Parameters.AddWithValue("d", documentId);
            claim.Parameters.AddWithValue("n", n);
            if (await claim.ExecuteNonQueryAsync(ct) == 0)
            {
                return AlreadyConfirmed();
            }
        }

        // O catálogo da versão do documento, o mesmo da rota de leituras: a unidade gravada é a que a tela mostrou.
        var exams = (await catalog.GetAsync(catalogVersion, ct)).Exames.ToDictionary(e => e.Id);
        var toInsert = new List<(Guid Reading, string Code, decimal Value, string? Unit, string? Ref)>();
        await using (var items = await db.CommandAsync("""
            select r.id, r.exam_code, r.std_value, r.std_unit, r.printed->>'referencia', x.decision, x.corrected_value
            from exams.readings r left join exams.decisions x on x.reading_id = r.id
            where r.document_id = @d and r.page = @n
              and r.exam_code is not null and coalesce(x.decision, 'certo') <> 'nao_e_exame'
            order by r.ordem
            """, ct))
        {
            items.Parameters.AddWithValue("d", documentId);
            items.Parameters.AddWithValue("n", n);
            await using var r = await items.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                var corrected = !r.IsDBNull(5) && r.GetString(5) == "corrigido";
                var value = corrected ? r.GetDecimal(6) : r.IsDBNull(2) ? (decimal?)null : r.GetDecimal(2);
                if (value is null)
                {
                    continue;
                }

                var code = r.GetString(1);
                toInsert.Add((r.GetGuid(0), code, value.Value,
                    LeiturasDoDocumento.SavedUnit(code, r.IsDBNull(3) ? null : r.GetString(3), exams), r.IsDBNull(4) ? null : r.GetString(4)));
            }
        }

        foreach (var (reading, code, value, unit, reference) in toInsert)
        {
            await using var insert = await db.CommandAsync("""
                insert into exams.results (id, child_id, exam_code, value, unit, ref_text, collected_at, lab_name, document_id,
                                           reading_id, confirmed_by, confirmed_at, versions)
                values (@id, @c, @code, @v, @unit, @ref, @col, @lab, @d, @r, @u, @now, @versions)
                """, ct);
            insert.Parameters.AddWithValue("id", Guid.CreateVersion7());
            insert.Parameters.AddWithValue("c", child);
            insert.Parameters.AddWithValue("code", code);
            insert.Parameters.AddWithValue("v", value);
            insert.Parameters.AddWithValue("unit", (object?)unit ?? DBNull.Value);
            insert.Parameters.AddWithValue("ref", (object?)reference ?? DBNull.Value);
            insert.Parameters.AddWithValue("col", collected.Value);
            insert.Parameters.AddWithValue("lab", (object?)lab ?? DBNull.Value);
            insert.Parameters.AddWithValue("d", documentId);
            insert.Parameters.AddWithValue("r", reading);
            insert.Parameters.AddWithValue("u", user.Value);
            insert.Parameters.AddWithValue("now", now);
            insert.Parameters.Add(new Npgsql.NpgsqlParameter("versions", NpgsqlDbType.Jsonb) { Value = versions });
            await insert.ExecuteNonQueryAsync(ct);
        }

        // Todas as páginas lidas confirmadas: o documento vira conferido. Página que falhou não trava.
        bool conferido;
        await using (var done = await db.CommandAsync("""
            update documents.documents set status = 'conferido', updated_at = @now
            where id = @d and status = 'aguardando_conferencia'
              and not exists (select 1 from documents.pages p
                              where p.document_id = @d and p.module_state = 'pronta' and p.confirmed_at is null)
            """, ct))
        {
            done.Parameters.AddWithValue("now", now);
            done.Parameters.AddWithValue("d", documentId);
            conferido = await done.ExecuteNonQueryAsync(ct) == 1;
        }

        // Conferido: nasce a entrada na linha do tempo, na mesma transação, com quem enviou como autor.
        if (conferido)
        {
            bool hasResults;
            await using (var any = await db.CommandAsync("select exists (select 1 from exams.results where document_id = @d)", ct))
            {
                any.Parameters.AddWithValue("d", documentId);
                hasResults = (bool)(await any.ExecuteScalarAsync(ct))!;
            }

            await timeline.RecordConferidoAsync(new ChildId(child), documentId, new UserId(uploader), hasResults, ct);
        }

        return Results.Created($"/api/v1/documents/{documentId}", new { resultados = toInsert.Count });
    }

    private static IResult AlreadyConfirmed() =>
        Problems.Of(StatusCodes.Status409Conflict, "pagina_ja_confirmada", "A página já foi confirmada.");
}
