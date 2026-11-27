using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.CodigoDoDia;

public sealed record CodigoDoDiaRequest(string? Codigo);

/// <summary>
/// POST /auth/step-up (v3, seção 7): sem código, manda o código do dia por SMS; com código, confere e grava
/// a confirmação forte na sessão, que vale até o fim do dia em Brasília (downloads pedem, Plano 3).
/// No máximo 5 erros por janela de 10 minutos: pedir outro código não zera as tentativas (achado R1-6).
/// </summary>
public static class CodigoDoDia
{
    private const int MaxTentativas = 5;
    private static readonly TimeSpan Validade = TimeSpan.FromMinutes(10);

    public static async Task<IResult> Handle(
        CodigoDoDiaRequest body, HttpContext http, AppDbContext db, TimeProvider clock, INotificationSender sender, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        var session = http.Request.Cookies[SessionClaims.CookieName]!;
        var sessionHash = Secrets.Hash(session);
        var now = clock.GetUtcNow();
        await using var tx = await db.Database.BeginTransactionAsync(ct);

        if (string.IsNullOrEmpty(body.Codigo))
        {
            // Código anterior ainda valendo: o novo herda as tentativas. Com as 5 gastas, nada muda e nenhum SMS sai até
            // a janela vencer; vencida, o pedido começa do zero. A resposta é a mesma passando do limite, como no link.
            var code = Secrets.NewCode();
            await using (var upsert = await db.CommandAsync("""
                insert into identity.step_up_codes (session_hash, code_hash, expires_at, attempts)
                values (@s, @c, @exp, 0)
                on conflict (session_hash) do update set code_hash = excluded.code_hash, expires_at = excluded.expires_at,
                    attempts = case when identity.step_up_codes.expires_at > @now then identity.step_up_codes.attempts else 0 end
                where identity.step_up_codes.expires_at <= @now or identity.step_up_codes.attempts < @max
                """, ct))
            {
                upsert.Parameters.AddWithValue("s", sessionHash);
                upsert.Parameters.AddWithValue("c", Secrets.CodeHash(session, code));
                upsert.Parameters.AddWithValue("exp", now + Validade);
                upsert.Parameters.AddWithValue("now", now);
                upsert.Parameters.AddWithValue("max", MaxTentativas);
                if (await upsert.ExecuteNonQueryAsync(ct) == 0)
                {
                    return Results.Accepted();
                }
            }

            string phone;
            await using (var find = await db.CommandAsync("select phone from identity.users where id = @u", ct))
            {
                find.Parameters.AddWithValue("u", user.Value);
                phone = (string)(await find.ExecuteScalarAsync(ct))!;
            }

            await tx.CommitAsync(ct);
            await sender.SendAsync(Channel.Sms, phone,
                Templates.Render(NotificationTemplate.CodigoDoDia, new Dictionary<string, string> { ["codigo"] = code }), ct);
            return Results.Accepted();
        }

        byte[] stored;
        int attempts;
        await using (var find = await db.CommandAsync(
            "select code_hash, attempts from identity.step_up_codes where session_hash = @s and expires_at > @now for update", ct))
        {
            find.Parameters.AddWithValue("s", sessionHash);
            find.Parameters.AddWithValue("now", now);
            await using var r = await find.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct) || r.GetInt32(1) >= MaxTentativas)
            {
                return Invalido();
            }

            stored = (byte[])r[0];
            attempts = r.GetInt32(1);
        }

        if (!Secrets.CodeMatches(session, body.Codigo, stored))
        {
            await using var fail = await db.CommandAsync("update identity.step_up_codes set attempts = @a where session_hash = @s", ct);
            fail.Parameters.AddWithValue("a", attempts + 1);
            fail.Parameters.AddWithValue("s", sessionHash);
            await fail.ExecuteNonQueryAsync(ct);
            await tx.CommitAsync(ct);
            return Invalido();
        }

        await using (var ok = await db.CommandAsync("""
            delete from identity.step_up_codes where session_hash = @s;
            update identity.sessions set strong_auth_at = @now where id_hash = @s;
            """, ct))
        {
            ok.Parameters.AddWithValue("s", sessionHash);
            ok.Parameters.AddWithValue("now", now);
            await ok.ExecuteNonQueryAsync(ct);
        }

        await tx.CommitAsync(ct);
        return Results.NoContent();
    }

    private static IResult Invalido() =>
        Problems.Of(StatusCodes.Status400BadRequest, "codigo_invalido", "Código inválido ou vencido. Peça outro.");
}
