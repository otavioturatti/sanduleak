using System.Security.Claims;
using System.Text.Encodings.Web;
using Microsoft.AspNetCore.Authentication;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity;

/// <summary>Sessão guardada no banco pelo hash do cookie: derrubável na hora (v3, seção 7).</summary>
public sealed class SessionAuthHandler(
    IOptionsMonitor<AuthenticationSchemeOptions> options, ILoggerFactory logger, UrlEncoder encoder,
    AppDbContext db, TimeProvider clock)
    : AuthenticationHandler<AuthenticationSchemeOptions>(options, logger, encoder)
{
    protected override async Task<AuthenticateResult> HandleAuthenticateAsync()
    {
        if (!Request.Cookies.TryGetValue(SessionClaims.CookieName, out var session) || string.IsNullOrEmpty(session))
        {
            return AuthenticateResult.NoResult();
        }

        await using var cmd = await db.CommandAsync("""
            select u.id, u.kind from identity.sessions s join identity.users u on u.id = s.user_id
            where s.id_hash = @h and s.revoked_at is null and s.expires_at > @now
            """, Context.RequestAborted);
        cmd.Parameters.AddWithValue("h", Secrets.Hash(session));
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        await using var reader = await cmd.ExecuteReaderAsync(Context.RequestAborted);
        if (!await reader.ReadAsync(Context.RequestAborted))
        {
            return AuthenticateResult.Fail("sessão inválida");
        }

        var identity = new ClaimsIdentity(
        [
            new Claim(SessionClaims.UserIdType, reader.GetGuid(0).ToString()),
            new Claim(SessionClaims.KindType, reader.GetString(1)),
            new Claim(SessionClaims.SessionHashType, Convert.ToHexString(Secrets.Hash(session))),
        ], SessionClaims.Scheme);
        return AuthenticateResult.Success(new AuthenticationTicket(new ClaimsPrincipal(identity), SessionClaims.Scheme));
    }
}
