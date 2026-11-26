using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Access.Concessoes;

public sealed record ConcederRequest(string? CodigoPessoal, string? Nivel, bool AteRevogar);

public sealed record MudarNivelRequest(string? Nivel);

/// <summary>
/// Concessões da criança (D08, D68): o responsável com vínculo aprovado concede pelo código pessoal, muda o nível e
/// revoga. 12 meses, ou "até eu revogar". Revogar não apaga o que a pessoa já registrou. Ninguém busca criança por nome.
/// </summary>
public static class Concessoes
{
    public static async Task<IResult> List(HttpContext http, AppDbContext db, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        await using var cmd = await db.CommandAsync("""
            select g.id, g.grantee_id, u.kind, u.display_name, g.level, g.kind, g.granted_at, g.expires_at, g.revoked_at is not null
            from access.grants g join identity.users u on u.id = g.grantee_id
            where g.child_id = @c order by g.granted_at desc
            """, ct);
        cmd.Parameters.AddWithValue("c", http.GetChild().Value);
        var items = new List<object>();
        await using var r = await cmd.ExecuteReaderAsync(ct);
        while (await r.ReadAsync(ct))
        {
            items.Add(new
            {
                grantId = r.GetGuid(0),
                granteeId = r.GetGuid(1),
                tipoUsuario = r.GetString(2),
                nome = r.IsDBNull(3) ? null : r.GetString(3),
                nivel = r.GetString(4),
                tipo = r.GetString(5),
                concedidaEm = r.GetFieldValue<DateTimeOffset>(6),
                expiraEm = r.IsDBNull(7) ? (DateTimeOffset?)null : r.GetFieldValue<DateTimeOffset>(7),
                revogada = r.GetBoolean(8),
            });
        }

        return Results.Ok(new { items });
    }

    public static async Task<IResult> Create(
        ConcederRequest body, HttpContext http, AppDbContext db, IPersonalCodeDirectory codes, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(codes);
        if (body.Nivel is not (null or "tudo" or "essencial"))
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", "Nível deve ser tudo ou essencial.");
        }

        if (body.CodigoPessoal is null || await codes.FindAsync(body.CodigoPessoal, ct) is not { } grantee
            || grantee.Kind is not (UserKind.Profissional or UserKind.Escola or UserKind.Instrutor))
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "codigo_desconhecido", "Código pessoal não encontrado.");
        }

        var child = http.GetChild();
        var now = clock.GetUtcNow();
        await using (var active = await db.CommandAsync("""
            select exists (select 1 from access.grants
                           where child_id = @c and grantee_id = @g and revoked_at is null and (expires_at is null or expires_at > @now))
            """, ct))
        {
            active.Parameters.AddWithValue("c", child.Value);
            active.Parameters.AddWithValue("g", grantee.User.Value);
            active.Parameters.AddWithValue("now", now);
            if ((bool)(await active.ExecuteScalarAsync(ct))!)
            {
                return Problems.Of(StatusCodes.Status409Conflict, "ja_tem_acesso", "Essa pessoa já tem acesso. Mude o nível.");
            }
        }

        // Concessão vencida pela data fica fechada na data em que venceu: só uma concessão aberta por pessoa e criança.
        await using (var close = await db.CommandAsync("""
            update access.grants set revoked_at = expires_at
            where child_id = @c and grantee_id = @g and revoked_at is null and expires_at <= @now
            """, ct))
        {
            close.Parameters.AddWithValue("c", child.Value);
            close.Parameters.AddWithValue("g", grantee.User.Value);
            close.Parameters.AddWithValue("now", now);
            await close.ExecuteNonQueryAsync(ct);
        }

        // Sem nível escolhido, o menor: essencial (para a escola e o instrutor o nível nem muda o que veem, D79).
        var level = body.Nivel ?? "essencial";
        var grant = GrantId.New();
        await using (var insert = await db.CommandAsync("""
            insert into access.grants (id, child_id, grantee_id, level, kind, granted_by, granted_at, expires_at)
            values (@id, @c, @g, @l, 'convite', @by, @now, @exp)
            """, ct))
        {
            // Dois cliques ao mesmo tempo: o índice ux_grants_open deixa passar um só; o outro vira 409.
            insert.Parameters.AddWithValue("id", grant.Value);
            insert.Parameters.AddWithValue("c", child.Value);
            insert.Parameters.AddWithValue("g", grantee.User.Value);
            insert.Parameters.AddWithValue("l", level);
            insert.Parameters.AddWithValue("by", http.User.GetUserId()!.Value.Value);
            insert.Parameters.AddWithValue("now", now);
            insert.Parameters.AddWithValue("exp", body.AteRevogar ? DBNull.Value : now.AddMonths(12));
            try
            {
                await insert.ExecuteNonQueryAsync(ct);
            }
            catch (Npgsql.PostgresException e) when (e.SqlState == Npgsql.PostgresErrorCodes.UniqueViolation)
            {
                return Problems.Of(StatusCodes.Status409Conflict, "ja_tem_acesso", "Essa pessoa já tem acesso. Mude o nível.");
            }
        }

        return Results.Created($"/api/v1/children/{child}/grants/{grant}", new { grantId = grant.Value, nivel = level });
    }

    public static async Task<IResult> ChangeLevel(Guid grantId, MudarNivelRequest body, HttpContext http, AppDbContext db, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        if (body.Nivel is not ("tudo" or "essencial"))
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", "Nível deve ser tudo ou essencial.");
        }

        await using var cmd = await db.CommandAsync(
            "update access.grants set level = @l where id = @id and child_id = @c and kind = 'convite' and revoked_at is null", ct);
        cmd.Parameters.AddWithValue("l", body.Nivel);
        cmd.Parameters.AddWithValue("id", grantId);
        cmd.Parameters.AddWithValue("c", http.GetChild().Value);
        return await cmd.ExecuteNonQueryAsync(ct) == 1 ? Results.NoContent() : Problems.NotFound();
    }

    public static async Task<IResult> Revoke(Guid grantId, HttpContext http, AppDbContext db, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        await using var cmd = await db.CommandAsync(
            "update access.grants set revoked_at = @now, revoked_by = @by where id = @id and child_id = @c and revoked_at is null", ct);
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        cmd.Parameters.AddWithValue("by", http.User.GetUserId()!.Value.Value);
        cmd.Parameters.AddWithValue("id", grantId);
        cmd.Parameters.AddWithValue("c", http.GetChild().Value);
        return await cmd.ExecuteNonQueryAsync(ct) == 1 ? Results.NoContent() : Problems.NotFound();
    }
}
