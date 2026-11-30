using System.Text.RegularExpressions;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Configuration;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.ConfirmarLink;

public sealed record ConfirmarLinkRequest(string? Token, string? DeviceId, bool? DispositivoCompartilhado);

/// <summary>
/// POST /auth/link/confirm: o clique no botão "Entrar" (D66). Aparelho já confiável: a sessão abre na hora e o
/// token é consumido. Aparelho novo (inclusive a primeira entrada): o token continua válido, e um código de 6 dígitos
/// vai por SMS, o canal contrário ao do link (D40); a sessão só abre em /auth/device/confirm.
/// </summary>
public static partial class ConfirmarLink
{
    public static readonly TimeSpan DuracaoDaSessao = SessionIssuer.DuracaoDaSessao;

    public static async Task<IResult> Handle(
        ConfirmarLinkRequest body, HttpContext http, AppDbContext db, TimeProvider clock, IAuditLog audit,
        IConfiguration config, INotificationSender sender, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        if (string.IsNullOrEmpty(body.Token) || body.DeviceId is null || !DeviceFormat().IsMatch(body.DeviceId))
        {
            return Invalido();
        }

        var now = clock.GetUtcNow();
        await using var tx = await db.Database.BeginTransactionAsync(ct);

        string email;
        string phone;
        DateTimeOffset expires;
        await using (var find = await db.CommandAsync("""
            select t.email, coalesce(u.phone, t.phone), t.expires_at,
                   exists (select 1 from identity.devices d where d.user_id = u.id and d.device_id = @dev and d.trusted_at is not null)
            from identity.login_tokens t left join identity.users u on u.email = t.email
            where t.token_hash = @h and t.used_at is null and t.expires_at > @now
            for update of t
            """, ct))
        {
            find.Parameters.AddWithValue("h", Secrets.Hash(body.Token));
            find.Parameters.AddWithValue("now", now);
            find.Parameters.AddWithValue("dev", body.DeviceId);
            await using var reader = await find.ExecuteReaderAsync(ct);
            if (!await reader.ReadAsync(ct))
            {
                return Invalido();
            }

            email = reader.GetString(0);
            phone = reader.GetString(1);
            expires = new DateTimeOffset(reader.GetDateTime(2), TimeSpan.Zero);
            if (reader.GetBoolean(3))
            {
                await reader.DisposeAsync();
                await ConsumeAsync(db, body.Token, now, ct);
                var user = await SessionIssuer.FindOrCreateUserAsync(db, email, phone, now, ct);
                await SessionIssuer.IssueAsync(http, db, audit, config, user, body.DeviceId, body.DispositivoCompartilhado ?? false, now, ct);
                await tx.CommitAsync(ct);
                return Results.NoContent();
            }
        }

        // Aparelho novo: um código por link e aparelho, e no máximo 3 aparelhos por link (revisão final do Plano 2:
        // trocar o aparelho não dá mais 5 tentativas sem fim). Pedir de novo não zera as tentativas nem gera outro código.
        // A resposta é a mesma passando do limite.
        var code = Secrets.NewCode();
        await using (var insert = await db.CommandAsync("""
            insert into identity.device_codes (token_hash, device_id, code_hash, expires_at, attempts, created_at)
            select @h, @dev, @c, @exp, 0, @now
            where (select count(*) from identity.device_codes where token_hash = @h) < 3
            on conflict (token_hash, device_id) do nothing
            """, ct))
        {
            insert.Parameters.AddWithValue("h", Secrets.Hash(body.Token));
            insert.Parameters.AddWithValue("dev", body.DeviceId);
            insert.Parameters.AddWithValue("c", Secrets.CodeHash(body.Token, code));
            insert.Parameters.AddWithValue("exp", expires);
            insert.Parameters.AddWithValue("now", now);
            if (await insert.ExecuteNonQueryAsync(ct) == 1)
            {
                await sender.SendAsync(Channel.Sms, phone,
                    Templates.Render(NotificationTemplate.CodigoDeAparelho, new Dictionary<string, string> { ["codigo"] = code }), ct);
            }
        }

        await tx.CommitAsync(ct);
        return Results.Accepted(value: new { precisaCodigo = true, canal = "sms" });
    }

    internal static async Task<bool> ConsumeAsync(AppDbContext db, string token, DateTimeOffset now, CancellationToken ct)
    {
        await using var consume = await db.CommandAsync(
            "update identity.login_tokens set used_at = @now where token_hash = @h and used_at is null and expires_at > @now", ct);
        consume.Parameters.AddWithValue("h", Secrets.Hash(token));
        consume.Parameters.AddWithValue("now", now);
        return await consume.ExecuteNonQueryAsync(ct) == 1;
    }

    internal static IResult Invalido() =>
        Problems.Of(StatusCodes.Status400BadRequest, "link_invalido", "Link inválido, usado ou vencido. Peça outro.");

    [GeneratedRegex("^[A-Za-z0-9_-]{1,64}$")]
    internal static partial Regex DeviceFormat();
}
