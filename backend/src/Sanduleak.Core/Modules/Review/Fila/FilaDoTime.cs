using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Review.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Review.Fila;

public sealed record ItemDaFilaDto(Guid ItemId, string Tipo, Guid SubjectId, string? Nome, DateTimeOffset CriadoEm, IReadOnlyList<string> Provas);

public sealed record FilaResponse(IReadOnlyList<ItemDaFilaDto> Items, string? NextCursor);

/// <summary>
/// GET /review/queue: os itens pendentes, do mais antigo para o mais novo, sem dado clínico nem da criança (tipo,
/// quem pediu, quando e o link de cada prova). GET /review/{itemId}/evidence?n=: a prova n, só enquanto o item está
/// pendente. Tudo pela conexão do papel sanduleak_review.
/// </summary>
public static class FilaDoTime
{
    public static async Task<IResult> List(string? tipo, string? cursor, ReviewDatabase review, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(review);
        var after = Cursor.Decode(cursor);
        if (tipo is not (null or "vinculo" or "selo") || (cursor is not null && after is null))
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", "Tipo deve ser vinculo ou selo; cursor válido.");
        }

        await using var db = review.Create();
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        var rows = new List<ItemDaFilaDto>();
        await using (var cmd = await db.CommandAsync("""
            select id, kind, subject_id, subject_name, created_at, cardinality(evidence_keys)
            from review.queue
            where status = 'pendente' and (@tipo::text is null or kind = @tipo)
              and (@first or (created_at, id) > (@at, @id))
            order by created_at, id
            limit @limit
            """, ct))
        {
            cmd.Parameters.Add(new Npgsql.NpgsqlParameter("tipo", NpgsqlTypes.NpgsqlDbType.Text) { Value = (object?)tipo ?? DBNull.Value });
            cmd.Parameters.AddWithValue("first", after is null);
            cmd.Parameters.AddWithValue("at", after?.At ?? DateTimeOffset.UnixEpoch);
            cmd.Parameters.AddWithValue("id", after?.Id ?? Guid.Empty);
            cmd.Parameters.AddWithValue("limit", Cursor.PageSize + 1);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                var id = r.GetGuid(0);
                rows.Add(new ItemDaFilaDto(id, r.GetString(1), r.GetGuid(2), r.IsDBNull(3) ? null : r.GetString(3),
                    r.GetFieldValue<DateTimeOffset>(4),
                    [.. Enumerable.Range(1, r.GetInt32(5)).Select(n => $"/api/v1/review/{id}/evidence?n={n}")]));
            }
        }

        string? next = null;
        if (rows.Count > Cursor.PageSize)
        {
            rows.RemoveAt(rows.Count - 1);
            next = Cursor.Encode(rows[^1].CriadoEm, rows[^1].ItemId);
        }

        await tx.CommitAsync(ct);
        return Results.Ok(new FilaResponse(rows, next));
    }

    public static async Task<IResult> Evidence(
        Guid itemId, int? n, HttpContext http, ReviewDatabase review, IObjectStorage storage, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(review);
        ArgumentNullException.ThrowIfNull(storage);
        string[]? keys = null;
        Guid? child = null;
        await using var db = review.Create();
        await using (var tx = await db.Database.BeginTransactionAsync(ct))
        {
            await using var cmd = await db.CommandAsync(
                "select evidence_keys, child_id from review.queue where id = @i and status = 'pendente'", ct);
            cmd.Parameters.AddWithValue("i", itemId);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            if (await r.ReadAsync(ct))
            {
                (keys, child) = ((string[])r[0], r.IsDBNull(1) ? null : r.GetGuid(1));
            }
        }

        var index = (n ?? 1) - 1;
        if (keys is null || index < 0 || index >= keys.Length
            || await storage.GetAsync(ReviewBuckets.Vinculo, keys[index], ct) is not { } file)
        {
            return Problems.NotFound();
        }

        // Quem abriu a certidão fica na cadeia da criança; o arquivo sai como anexo e sem cache (D67).
        await using (var tx = await db.Database.BeginTransactionAsync(ct))
        {
            await Audit.Contracts.AuditLogs.For(db, clock).RecordAsync(new Audit.Contracts.AuditEntry(
                Identity.Contracts.SessionClaims.GetUserId(http.User),
                child is null ? null : new ChildId(child.Value), "vinculo.ver_prova", itemId.ToString(),
                Audit.Contracts.AuditResult.Permitido), ct);
            await tx.CommitAsync(ct);
        }

        http.Response.Headers.CacheControl = "no-store";
        return Results.File(file.Data, file.ContentType, $"prova-{n ?? 1}");
    }
}
