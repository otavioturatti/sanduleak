using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.TrocarCanal;

public sealed record TrocarCanalRequest(string? Canal, string? NovoValor);

/// <summary>
/// POST /auth/channel (D66): quem perdeu um canal entra pelo outro e troca o perdido na hora. O trabalho do dia segue;
/// downloads e espaço reservado travam por 24 horas, e o contato antigo recebe o aviso CanalTrocado.
/// </summary>
public static class TrocarCanal
{
    public static readonly TimeSpan Trava = TimeSpan.FromHours(24);

    public static async Task<IResult> Handle(
        TrocarCanalRequest body, HttpContext http, AppDbContext db, TimeProvider clock, INotificationSender sender, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        var (column, value, channel) = body.Canal switch
        {
            "email" => ("email", ContactFormat.NormalizeEmail(body.NovoValor), Channel.Email),
            "celular" => ("phone", ContactFormat.NormalizePhone(body.NovoValor), Channel.Sms),
            _ => (null, null, Channel.Email),
        };
        if (column is null || value is null)
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", "Canal ou contato fora do formato.");
        }

        // Um canal trocado trava a troca do outro por 24 horas: a conta guarda sempre um canal antigo, que recebeu o aviso
        // CanalTrocado e ainda serve para o dono entrar e falar com o time (revisão final do Plano 2).
        await using (var recent = await db.CommandAsync("""
            select exists (select 1 from identity.channel_changes
                           where user_id = @u and channel <> @c and downloads_locked_until > @now)
            """, ct))
        {
            recent.Parameters.AddWithValue("u", user.Value);
            recent.Parameters.AddWithValue("c", body.Canal!);
            recent.Parameters.AddWithValue("now", clock.GetUtcNow());
            if ((bool)(await recent.ExecuteScalarAsync(ct))!)
            {
                return Problems.Of(StatusCodes.Status409Conflict, "troca_recente",
                    "O outro contato foi trocado nas últimas 24 horas. Tente de novo depois ou fale com o time.");
            }
        }

        // A coluna vem da tabela fixa acima, nunca do pedido.
        await using (var taken = await db.CommandAsync($"select exists (select 1 from identity.users where {column} = @v and id <> @u)", ct))
        {
            taken.Parameters.AddWithValue("v", value);
            taken.Parameters.AddWithValue("u", user.Value);
            if ((bool)(await taken.ExecuteScalarAsync(ct))!)
            {
                return Problems.Of(StatusCodes.Status409Conflict, "contato_em_uso", "Esse contato já está em outra conta.");
            }
        }

        string old;
        await using (var update = await db.CommandAsync($"""
            update identity.users u set {column} = @v from identity.users before
            where u.id = @u and before.id = u.id
            returning before.{column}
            """, ct))
        {
            update.Parameters.AddWithValue("v", value);
            update.Parameters.AddWithValue("u", user.Value);
            old = (string)(await update.ExecuteScalarAsync(ct))!;
        }

        var now = clock.GetUtcNow();
        await using (var record = await db.CommandAsync("""
            insert into identity.channel_changes (id, user_id, channel, changed_at, downloads_locked_until)
            values (@id, @u, @c, @now, @until)
            """, ct))
        {
            record.Parameters.AddWithValue("id", Guid.CreateVersion7());
            record.Parameters.AddWithValue("u", user.Value);
            record.Parameters.AddWithValue("c", body.Canal!);
            record.Parameters.AddWithValue("now", now);
            record.Parameters.AddWithValue("until", now + Trava);
            await record.ExecuteNonQueryAsync(ct);
        }

        if (!string.Equals(old, value, StringComparison.Ordinal))
        {
            await sender.SendAsync(channel, old, Templates.Render(NotificationTemplate.CanalTrocado, new Dictionary<string, string>()), ct);
        }

        return Results.NoContent();
    }

    /// <summary>Downloads e espaço reservado travados por troca de canal nas últimas 24 horas (Plano 3 consulta).</summary>
    public static async Task<bool> DownloadsLockedAsync(AppDbContext db, UserId user, DateTimeOffset now, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(db);
        await using var cmd = await db.CommandAsync(
            "select exists (select 1 from identity.channel_changes where user_id = @u and downloads_locked_until > @now)", ct);
        cmd.Parameters.AddWithValue("u", user.Value);
        cmd.Parameters.AddWithValue("now", now);
        return (bool)(await cmd.ExecuteScalarAsync(ct))!;
    }
}
