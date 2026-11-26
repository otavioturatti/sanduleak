using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.Sair;

/// <summary>POST /auth/logout: derruba a sessão no banco na hora e apaga o cookie.</summary>
public static class Sair
{
    public static async Task<IResult> Handle(
        HttpContext http, AppDbContext db, TimeProvider clock, Microsoft.Extensions.Configuration.IConfiguration config, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        if (http.Request.Cookies.TryGetValue(SessionClaims.CookieName, out var session) && !string.IsNullOrEmpty(session))
        {
            await using var revoke = await db.CommandAsync(
                "update identity.sessions set revoked_at = @now where id_hash = @h and revoked_at is null", ct);
            revoke.Parameters.AddWithValue("now", clock.GetUtcNow());
            revoke.Parameters.AddWithValue("h", Secrets.Hash(session));
            await revoke.ExecuteNonQueryAsync(ct);
        }

        http.Response.Cookies.Delete(SessionClaims.CookieName, new CookieOptions
        {
            HttpOnly = true,
            Secure = SessionClaims.SecureCookie(config),
            SameSite = SameSiteMode.Strict,
            Path = "/",
        });
        return Results.NoContent();
    }
}
