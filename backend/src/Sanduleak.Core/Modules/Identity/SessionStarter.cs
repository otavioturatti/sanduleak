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
        string currentKind;
        await using (var cmd = await db.CommandAsync("select kind from identity.users where id = @u", ct))
        {
            cmd.Parameters.AddWithValue("u", user.Value);
            currentKind = (string)(await cmd.ExecuteScalarAsync(ct))!;
        }

        if (currentKind == UserKinds.Code(kind))
        {
            return user;
        }

        // Conta travada por entrada sem convite: o primeiro login por link mágico sempre nasce "responsavel" (D06).
        // Aceitar um convite depois de um tipo diferente só converte a conta se ela nunca teve criança vinculada
        // como responsável de verdade; com vínculo real, a conversão fica recusada (409 conta_de_outro_tipo).
        if (currentKind != UserKinds.Code(UserKind.Responsavel))
        {
            return null;
        }

        await using (var guardianCheck = await db.CommandAsync(
            "select exists (select 1 from children.guardians where user_id = @u and removed_at is null)", ct))
        {
            guardianCheck.Parameters.AddWithValue("u", user.Value);
            if ((bool)(await guardianCheck.ExecuteScalarAsync(ct))!)
            {
                return null;
            }
        }

        await using (var convert = await db.CommandAsync("update identity.users set kind = @k where id = @u", ct))
        {
            convert.Parameters.AddWithValue("k", UserKinds.Code(kind));
            convert.Parameters.AddWithValue("u", user.Value);
            await convert.ExecuteNonQueryAsync(ct);
        }

        await audit.RecordAsync(new AuditEntry(user, null, "conta.converter_tipo", user.Value.ToString(), AuditResult.Permitido), ct);
        return user;
    }

    public async Task<UserId?> FindByEmailAsync(string email, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("select id from identity.users where email = @e", ct);
        cmd.Parameters.AddWithValue("e", email);
        return await cmd.ExecuteScalarAsync(ct) is Guid id ? new UserId(id) : null;
    }

    public Task StartAsync(HttpContext http, UserId user, string deviceId, bool dispositivoCompartilhado, CancellationToken ct) =>
        SessionIssuer.IssueAsync(http, db, audit, config, user, deviceId, dispositivoCompartilhado, clock.GetUtcNow(), ct);
}
