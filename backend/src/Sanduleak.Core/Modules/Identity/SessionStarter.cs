using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Configuration;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity;

/// <summary>A porta de Identity para quem nasce por convite ou link de visita, na transação do pedido.</summary>
public sealed class SessionStarter(AppDbContext db, IAuditLog audit, IConfiguration config, TimeProvider clock) : ISessionStarter
{
    public async Task<UserId?> FindOrCreateAsync(string email, string phone, UserKind kind, string? name, CancellationToken ct)
    {
        var user = await SessionIssuer.FindOrCreateUserAsync(db, email, phone, UserKinds.Code(kind), name, clock.GetUtcNow(), ct);
        await using var cmd = await db.CommandAsync("select kind from identity.users where id = @u", ct);
        cmd.Parameters.AddWithValue("u", user.Value);
        return (string?)await cmd.ExecuteScalarAsync(ct) == UserKinds.Code(kind) ? user : null;
    }

    public async Task<UserId?> FindByEmailAsync(string email, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("select id from identity.users where email = @e", ct);
        cmd.Parameters.AddWithValue("e", email);
        return await cmd.ExecuteScalarAsync(ct) is Guid id ? new UserId(id) : null;
    }

    public Task StartAsync(HttpContext http, UserId user, string deviceId, CancellationToken ct) =>
        SessionIssuer.IssueAsync(http, db, audit, config, user, deviceId, clock.GetUtcNow(), ct);
}
