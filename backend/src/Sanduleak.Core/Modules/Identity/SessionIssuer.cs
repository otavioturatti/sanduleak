using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Configuration;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity;

/// <summary>Abre a sessão (cookie de 30 dias), registra o aparelho como confiável e grava o evento.</summary>
internal static class SessionIssuer
{
    public static readonly TimeSpan DuracaoDaSessao = TimeSpan.FromDays(30);

    public static async Task IssueAsync(
        HttpContext http, AppDbContext db, IAuditLog audit, IConfiguration config, UserId user, string device,
        DateTimeOffset now, CancellationToken ct)
    {
        var session = Secrets.NewToken();
        await using (var insert = await db.CommandAsync("""
            insert into identity.sessions (id_hash, user_id, device_id, created_at, expires_at)
            values (@h, @u, @d, @now, @exp);
            insert into identity.devices (user_id, device_id, trusted_at, last_seen_at)
            values (@u, @d, @now, @now)
            on conflict (user_id, device_id) do update set trusted_at = coalesce(identity.devices.trusted_at, excluded.trusted_at),
                last_seen_at = excluded.last_seen_at;
            """, ct))
        {
            insert.Parameters.AddWithValue("h", Secrets.Hash(session));
            insert.Parameters.AddWithValue("u", user.Value);
            insert.Parameters.AddWithValue("d", device);
            insert.Parameters.AddWithValue("now", now);
            insert.Parameters.AddWithValue("exp", now + DuracaoDaSessao);
            await insert.ExecuteNonQueryAsync(ct);
        }

        await audit.RecordAsync(new AuditEntry(user, null, "sessao.criar", null, AuditResult.Permitido), ct);
        http.Response.Cookies.Append(SessionClaims.CookieName, session, new CookieOptions
        {
            HttpOnly = true,
            Secure = SessionClaims.SecureCookie(config),
            SameSite = SameSiteMode.Strict,
            Path = "/",
            Expires = now + DuracaoDaSessao,
        });
    }

    /// <summary>A conta do e-mail; na primeira entrada, nasce como responsável com a Conta opaca do motor.</summary>
    public static Task<UserId> FindOrCreateUserAsync(AppDbContext db, string email, string phone, DateTimeOffset now, CancellationToken ct) =>
        FindOrCreateUserAsync(db, email, phone, "responsavel", null, now, ct);

    public static async Task<UserId> FindOrCreateUserAsync(
        AppDbContext db, string email, string phone, string kind, string? name, DateTimeOffset now, CancellationToken ct)
    {
        await using var upsert = await db.CommandAsync("""
            insert into identity.users (id, kind, display_name, email, phone, ingestion_account, created_at)
            values (@id, @k, @n, @e, @p, @acc, @now)
            on conflict (email) do update set email = excluded.email
            returning id
            """, ct);
        upsert.Parameters.AddWithValue("k", kind);
        upsert.Parameters.AddWithValue("n", (object?)name ?? DBNull.Value);
        upsert.Parameters.AddWithValue("id", Guid.CreateVersion7());
        upsert.Parameters.AddWithValue("e", email);
        upsert.Parameters.AddWithValue("p", phone);
        upsert.Parameters.AddWithValue("acc", Secrets.NewIngestionAccount());
        upsert.Parameters.AddWithValue("now", now);
        return new UserId((Guid)(await upsert.ExecuteScalarAsync(ct))!);
    }
}
