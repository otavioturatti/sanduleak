using System.Text.RegularExpressions;
using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Modules.Review.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Review.Decidir;

public sealed record DecisaoRequest(string? Decisao, string? Base, string? Conselho, string? Numero, string? Uf);

/// <summary>
/// POST /review/{itemId}/decision (D64, D67): o revisor aprova ou recusa, com a base da decisão. Vínculo: grava o
/// resultado no responsável (o histórico só vale aprovado). Selo aprovado: identity.verifications por 12 meses, com
/// conselho, número e UF. Quem, quando e com base em quê ficam no item e o evento vai para a cadeia. A prova é apagada
/// do armazenamento depois da decisão.
/// </summary>
public static partial class DecidirItem
{
    public static readonly TimeSpan ValidadeDoSelo = TimeSpan.FromDays(365);

    public static async Task<IResult> Handle(
        Guid itemId, DecisaoRequest body, HttpContext http, ReviewDatabase review, IObjectStorage storage, TimeProvider clock,
        CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(review);
        ArgumentNullException.ThrowIfNull(storage);
        var basis = body.Base?.Trim();
        if (body.Decisao is not ("aprovado" or "recusado") || basis is not { Length: >= 1 and <= 500 })
        {
            return Invalido("Decisão deve ser aprovado ou recusado, com a base (até 500 caracteres).");
        }

        var revisor = http.User.GetUserId()!.Value;
        var now = clock.GetUtcNow();
        await using var db = review.Create();
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        string kind;
        Guid? child;
        Guid subject;
        string[] keys;
        await using (var find = await db.CommandAsync("""
            select kind, child_id, subject_id, evidence_keys, status from review.queue where id = @i for update
            """, ct))
        {
            find.Parameters.AddWithValue("i", itemId);
            await using var r = await find.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct))
            {
                return Problems.NotFound();
            }

            if (r.GetString(4) != "pendente")
            {
                return Problems.Of(StatusCodes.Status409Conflict, "ja_decidido", "Esse item já foi decidido.");
            }

            (kind, child, subject, keys) = (r.GetString(0), r.IsDBNull(1) ? null : r.GetGuid(1), r.GetGuid(2), (string[])r[3]);
        }

        if (subject == revisor.Value)
        {
            return Problems.Of(StatusCodes.Status409Conflict, "proprio_item", "Outra pessoa do time decide o seu próprio pedido.");
        }

        var approved = body.Decisao == "aprovado";
        var council = body.Conselho?.Trim().ToUpperInvariant();
        var number = body.Numero?.Trim();
        var uf = body.Uf?.Trim().ToUpperInvariant();
        if (kind == "selo" && approved
            && (council is null || !CouncilFormat().IsMatch(council) || number is not { Length: >= 1 and <= 20 }
                || uf is null || !UfFormat().IsMatch(uf)))
        {
            return Invalido("Para aprovar o selo, informe conselho, número e UF.");
        }

        await using (var decide = await db.CommandAsync("""
            update review.queue set status = @d, decided_by = @r, decided_at = @now, basis = @b, evidence_keys = '{}'
            where id = @i
            """, ct))
        {
            decide.Parameters.AddWithValue("d", body.Decisao);
            decide.Parameters.AddWithValue("r", revisor.Value);
            decide.Parameters.AddWithValue("now", now);
            decide.Parameters.AddWithValue("b", basis);
            decide.Parameters.AddWithValue("i", itemId);
            await decide.ExecuteNonQueryAsync(ct);
        }

        // As chaves saem do item e vão para a lista a apagar, na mesma transação: nenhuma fica sem registro.
        foreach (var key in keys)
        {
            await using var purge = await db.CommandAsync("""
                insert into review.evidence_purge (bucket, key, created_at) values (@b, @k, @now) on conflict do nothing
                """, ct);
            purge.Parameters.AddWithValue("b", ReviewBuckets.Vinculo);
            purge.Parameters.AddWithValue("k", key);
            purge.Parameters.AddWithValue("now", now);
            await purge.ExecuteNonQueryAsync(ct);
        }

        var audit = AuditLogs.For(db, clock);
        if (kind == "vinculo")
        {
            await using (var bond = await db.CommandAsync("""
                update children.guardians set proof_result = @d, proof_checked_by = @r, proof_checked_at = @now
                where child_id = @c and user_id = @s and proof_result = 'pendente'
                """, ct))
            {
                bond.Parameters.AddWithValue("d", body.Decisao);
                bond.Parameters.AddWithValue("r", revisor.Value);
                bond.Parameters.AddWithValue("now", now);
                bond.Parameters.AddWithValue("c", child!.Value);
                bond.Parameters.AddWithValue("s", subject);
                await bond.ExecuteNonQueryAsync(ct);
            }

            await audit.RecordAsync(new AuditEntry(revisor, new ChildId(child.Value), approved ? "vinculo.aprovar" : "vinculo.recusar",
                itemId.ToString(), AuditResult.Permitido), ct);
        }
        else
        {
            if (approved)
            {
                await using var seal = await db.CommandAsync("""
                    insert into identity.verifications (id, user_id, council, number, uf, valid_until, decided_by, decided_at, basis, queue_id)
                    values (@id, @s, @council, @number, @uf, @until, @r, @now, @b, @i)
                    """, ct);
                seal.Parameters.AddWithValue("id", Guid.CreateVersion7());
                seal.Parameters.AddWithValue("s", subject);
                seal.Parameters.AddWithValue("council", council!);
                seal.Parameters.AddWithValue("number", number!);
                seal.Parameters.AddWithValue("uf", uf!);
                seal.Parameters.AddWithValue("until", now + ValidadeDoSelo);
                seal.Parameters.AddWithValue("r", revisor.Value);
                seal.Parameters.AddWithValue("now", now);
                seal.Parameters.AddWithValue("b", basis);
                seal.Parameters.AddWithValue("i", itemId);
                await seal.ExecuteNonQueryAsync(ct);
            }

            await audit.RecordAsync(new AuditEntry(revisor, null, approved ? "selo.aprovar" : "selo.recusar",
                subject.ToString(), AuditResult.Permitido), ct);
        }

        // Avisa o interessado, na mesma transação da decisão: nenhum dado clínico, só "entre para ver" (D63).
        await Outboxes.For(db, clock).EnqueueAsync(new UserId(subject), Channel.Email, NotificationTemplate.SolicitacaoDecidida, ct);

        await tx.CommitAsync(ct);
        await PurgeEvidenceAsync(review, storage, ct);
        return Results.NoContent();
    }

    /// <summary>
    /// Apaga do S3 toda prova da lista (desta decisão e de decisões anteriores em que o S3 falhou) e tira a linha. Falha
    /// do S3 não derruba a resposta: a decisão já está gravada e a chave continua na lista para a próxima vez (D67).
    /// </summary>
    private static async Task PurgeEvidenceAsync(ReviewDatabase review, IObjectStorage storage, CancellationToken ct)
    {
        await using var db = review.Create();
        var pending = new List<(string Bucket, string Key)>();
        await using (var tx = await db.Database.BeginTransactionAsync(ct))
        {
            await using var list = await db.CommandAsync("select bucket, key from review.evidence_purge order by created_at limit 100", ct);
            await using var r = await list.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                pending.Add((r.GetString(0), r.GetString(1)));
            }
        }

        foreach (var (bucket, key) in pending)
        {
            try
            {
                await storage.DeleteAsync(bucket, key, ct);
            }
            catch (Amazon.Runtime.AmazonServiceException)
            {
                continue;
            }
            catch (HttpRequestException)
            {
                continue;
            }

            await using var tx = await db.Database.BeginTransactionAsync(ct);
            await using var done = await db.CommandAsync("delete from review.evidence_purge where bucket = @b and key = @k", ct);
            done.Parameters.AddWithValue("b", bucket);
            done.Parameters.AddWithValue("k", key);
            await done.ExecuteNonQueryAsync(ct);
            await tx.CommitAsync(ct);
        }
    }

    private static IResult Invalido(string title) => Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", title);

    [GeneratedRegex("^[A-Z]{2,20}$")]
    private static partial Regex CouncilFormat();

    [GeneratedRegex("^[A-Z]{2}$")]
    private static partial Regex UfFormat();
}
