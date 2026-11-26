using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.DependencyInjection;
using Sanduleak.Core.Data;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.Contracts;

/// <summary>
/// Rotas com * da v3 (downloads): exigem o código do dia confirmado nesta sessão hoje e nenhuma troca de canal nas
/// últimas 24 horas. Troca de canal vem primeiro (423 downloads_travados: o código não resolve); sem código, 403
/// codigo_do_dia. Vai depois do RequireChild: a recusa desfaz a transação e nada sai.
/// </summary>
public static class RequireStrongAuthFilter
{
    public static RouteHandlerBuilder RequireStrongAuth(this RouteHandlerBuilder builder)
    {
        ArgumentNullException.ThrowIfNull(builder);
        return builder.RequireAuthorization().AddEndpointFilter(async (ctx, next) =>
        {
            var http = ctx.HttpContext;
            var ct = http.RequestAborted;
            var user = http.User.GetUserId() ?? throw new InvalidOperationException("rota forte sem sessão");
            var db = http.RequestServices.GetRequiredService<AppDbContext>();
            var now = http.RequestServices.GetRequiredService<TimeProvider>().GetUtcNow();

            if (await TrocarCanal.TrocarCanal.DownloadsLockedAsync(db, user, now, ct))
            {
                return Problems.Of(StatusCodes.Status423Locked, "downloads_travados",
                    "Um contato da conta foi trocado nas últimas 24 horas. Os downloads voltam depois disso.");
            }

            DateTimeOffset? confirmedAt = null;
            var session = http.User.FindFirst(SessionClaims.SessionHashType)?.Value;
            if (session is not null)
            {
                await using var cmd = await db.CommandAsync(
                    "select strong_auth_at from identity.sessions where id_hash = @h and user_id = @u", ct);
                cmd.Parameters.AddWithValue("h", Convert.FromHexString(session));
                cmd.Parameters.AddWithValue("u", user.Value);
                confirmedAt = await cmd.ExecuteScalarAsync(ct) is DateTime at ? new DateTimeOffset(at, TimeSpan.Zero) : null;
            }

            if (!StrongAuth.IsToday(confirmedAt, now))
            {
                return Problems.Of(StatusCodes.Status403Forbidden, "codigo_do_dia", "Confirme o código do dia para baixar.");
            }

            return await next(ctx);
        });
    }
}
