using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Children.MinhasCriancas;

public sealed record CriancaItem(Guid ChildId, string Nome, DateOnly DataNascimento, string? Perfil, string? Nivel, string? Vinculo);

public sealed record MinhasCriancasResponse(IReadOnlyList<CriancaItem> Items, string? NextCursor);

/// <summary>
/// GET /me/children: as crianças em que a pessoa tem acesso ativo, com o perfil e o nível, e as que ela criou
/// e ainda esperam a conferência do vínculo (perfil nulo). Ninguém busca criança por nome.
/// </summary>
public static class MinhasCriancas
{
    public static async Task<IResult> Handle(
        HttpContext http, AppDbContext db, TimeProvider clock, string? cursor, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        var after = Cursor.Decode(cursor);

        await using var cmd = await db.CommandAsync("""
            select c.id, c.name, c.created_at, g.proof_result, a.level, a.kind,
                   (select u.kind from identity.users u where u.id = @u), c.birth_date
            from children.children c
            left join children.guardians g on g.child_id = c.id and g.user_id = @u and g.removed_at is null
            left join lateral (
                select x.level, x.kind from access.grants x
                where x.child_id = c.id and x.grantee_id = @u and x.revoked_at is null
                  and (x.expires_at is null or x.expires_at > @now)
                order by x.granted_at desc limit 1) a on true
            where (g.user_id is not null or a.level is not null)
              and (@after_at::timestamptz is null or (c.created_at, c.id) > (@after_at, @after_id))
            order by c.created_at, c.id
            limit @n
            """, ct);
        cmd.Parameters.AddWithValue("u", user.Value);
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        cmd.Parameters.AddWithValue("after_at", (object?)after?.At ?? DBNull.Value);
        cmd.Parameters.AddWithValue("after_id", (object?)after?.Id ?? Guid.Empty);
        cmd.Parameters.AddWithValue("n", Cursor.PageSize + 1);

        var items = new List<CriancaItem>();
        var last = default((DateTimeOffset, Guid));
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        while (await reader.ReadAsync(ct))
        {
            var proof = reader.IsDBNull(3) ? null : reader.GetString(3);
            var level = reader.IsDBNull(4) ? null : reader.GetString(4);
            var profile = AccessProfiles.From(proof == "aprovado", reader.GetString(6), level,
                reader.IsDBNull(5) ? null : reader.GetString(5), anyGrant: false);
            items.Add(new CriancaItem(reader.GetGuid(0), reader.GetString(1), DateOnly.FromDateTime(reader.GetDateTime(7)),
                profile is null ? null : AccessProfiles.Code(profile.Value),
                profile == AccessProfile.Responsavel ? null : level, proof));
            last = (new DateTimeOffset(reader.GetDateTime(2), TimeSpan.Zero), reader.GetGuid(0));
        }

        string? next = null;
        if (items.Count > Cursor.PageSize)
        {
            items.RemoveAt(items.Count - 1);
            var tail = items[^1];
            next = Cursor.Encode(last.Item1, tail.ChildId);
        }

        return Results.Ok(new MinhasCriancasResponse(items, next));
    }
}
