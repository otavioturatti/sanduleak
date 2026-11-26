using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Access.Policy;

/// <summary>
/// Resolve o perfil da pessoa na criança a cada pedido (revogação vale na hora) e aplica a matriz.
/// Responsável só com vínculo aprovado (D67). Escola e instrutor são sempre "Escola" (D79).
/// </summary>
public sealed class AccessPolicy(AppDbContext db, TimeProvider clock) : IAccessPolicy
{
    public async Task<AccessDecision> DecideAsync(UserId user, ChildId child, ChildAction action, CancellationToken ct)
    {
        var profile = await ProfileAsync(user, child, ct);
        return profile is null ? AccessDecision.Denied : new AccessDecision(profile, PermissionMatrix.For(profile.Value, action));
    }

    private async Task<AccessProfile?> ProfileAsync(UserId user, ChildId child, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("""
            select
              exists (select 1 from children.guardians g
                      where g.child_id = @c and g.user_id = @u and g.removed_at is null and g.proof_result = 'aprovado'),
              (select u.kind from identity.users u where u.id = @u),
              (select a.level from access.grants a
               where a.child_id = @c and a.grantee_id = @u and a.revoked_at is null
                 and (a.expires_at is null or a.expires_at > @now)
               order by a.granted_at desc limit 1),
              (select a.kind from access.grants a
               where a.child_id = @c and a.grantee_id = @u and a.revoked_at is null
                 and (a.expires_at is null or a.expires_at > @now)
               order by a.granted_at desc limit 1),
              exists (select 1 from access.grants a where a.child_id = @c and a.grantee_id = @u)
            """, ct);
        cmd.Parameters.AddWithValue("c", child.Value);
        cmd.Parameters.AddWithValue("u", user.Value);
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        await reader.ReadAsync(ct);

        return AccessProfiles.From(
            reader.GetBoolean(0),
            reader.IsDBNull(1) ? null : reader.GetString(1),
            reader.IsDBNull(2) ? null : reader.GetString(2),
            reader.IsDBNull(3) ? null : reader.GetString(3),
            reader.GetBoolean(4));
    }
}
