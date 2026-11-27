using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.TrocarCanal;

public sealed record TrocarCanalRequest(string? Canal, string? NovoValor, string? Codigo);

/// <summary>
/// POST /auth/channel (D66): quem perdeu um canal entra pelo outro e troca o perdido. Dois passos (achado R1-1): sem código,
/// manda um código de 6 dígitos ao contato novo e não grava nada; com o código, confere e só então grava. O trabalho do dia
/// segue; downloads e espaço reservado travam por 24 horas, e o contato antigo recebe o aviso CanalTrocado.
/// </summary>
public static class TrocarCanal
{
    public static readonly TimeSpan Trava = TimeSpan.FromHours(24);
    private static readonly TimeSpan ValidadeDoCodigo = TimeSpan.FromMinutes(10);
    private const int MaxTentativas = 5;

    public static async Task<IResult> Handle(
        TrocarCanalRequest body, HttpContext http, AppDbContext db, TimeProvider clock, INotificationSender sender, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(sender);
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

        // O código fica preso à sessão e ao contato novo: o hash leva o segredo da sessão, que o banco não guarda, e o
        // contato. Código pedido para um contato não confirma outro.
        var session = http.Request.Cookies[SessionClaims.CookieName]!;
        var sessionHash = Secrets.Hash(session);
        var secret = session + ":" + value;
        var now = clock.GetUtcNow();
        await using var tx = await db.Database.BeginTransactionAsync(ct);

        // Um canal trocado trava a troca do outro por 24 horas: a conta guarda sempre um canal antigo, que recebeu o aviso
        // CanalTrocado e ainda serve para o dono entrar e falar com o time (revisão final do Plano 2).
        await using (var recent = await db.CommandAsync("""
            select exists (select 1 from identity.channel_changes
                           where user_id = @u and channel <> @c and downloads_locked_until > @now)
            """, ct))
        {
            recent.Parameters.AddWithValue("u", user.Value);
            recent.Parameters.AddWithValue("c", body.Canal!);
            recent.Parameters.AddWithValue("now", now);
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

        if (string.IsNullOrEmpty(body.Codigo))
        {
            // Passo 1: um código por sessão e canal, mandado ao contato novo. Código anterior ainda valendo: o novo herda as
            // tentativas; com as 5 gastas, nada muda e nada sai até ele vencer. A resposta é a mesma passando do limite.
            var code = Secrets.NewCode();
            await using (var upsert = await db.CommandAsync("""
                insert into identity.channel_codes (session_hash, channel, code_hash, expires_at, attempts)
                values (@s, @c, @h, @exp, 0)
                on conflict (session_hash, channel) do update set code_hash = excluded.code_hash, expires_at = excluded.expires_at,
                    attempts = case when identity.channel_codes.expires_at > @now then identity.channel_codes.attempts else 0 end
                where identity.channel_codes.expires_at <= @now or identity.channel_codes.attempts < @max
                """, ct))
            {
                upsert.Parameters.AddWithValue("s", sessionHash);
                upsert.Parameters.AddWithValue("c", body.Canal!);
                upsert.Parameters.AddWithValue("h", Secrets.CodeHash(secret, code));
                upsert.Parameters.AddWithValue("exp", now + ValidadeDoCodigo);
                upsert.Parameters.AddWithValue("now", now);
                upsert.Parameters.AddWithValue("max", MaxTentativas);
                if (await upsert.ExecuteNonQueryAsync(ct) == 0)
                {
                    return Results.Accepted();
                }
            }

            await tx.CommitAsync(ct);
            await sender.SendAsync(channel, value,
                Templates.Render(NotificationTemplate.CodigoDeAparelho, new Dictionary<string, string> { ["codigo"] = code }), ct);
            return Results.Accepted();
        }

        // Passo 2: o código que chegou no contato novo. No máximo 5 erros; na quinta o código morre.
        byte[] stored;
        int attempts;
        await using (var find = await db.CommandAsync("""
            select code_hash, attempts from identity.channel_codes
            where session_hash = @s and channel = @c and expires_at > @now
            for update
            """, ct))
        {
            find.Parameters.AddWithValue("s", sessionHash);
            find.Parameters.AddWithValue("c", body.Canal!);
            find.Parameters.AddWithValue("now", now);
            await using var r = await find.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct) || r.GetInt32(1) >= MaxTentativas)
            {
                return CodigoInvalido();
            }

            stored = (byte[])r[0];
            attempts = r.GetInt32(1);
        }

        if (!Secrets.CodeMatches(secret, body.Codigo, stored))
        {
            await using var fail = await db.CommandAsync(
                "update identity.channel_codes set attempts = @a where session_hash = @s and channel = @c", ct);
            fail.Parameters.AddWithValue("a", attempts + 1);
            fail.Parameters.AddWithValue("s", sessionHash);
            fail.Parameters.AddWithValue("c", body.Canal!);
            await fail.ExecuteNonQueryAsync(ct);
            await tx.CommitAsync(ct);
            return CodigoInvalido();
        }

        await using (var used = await db.CommandAsync("delete from identity.channel_codes where session_hash = @s and channel = @c", ct))
        {
            used.Parameters.AddWithValue("s", sessionHash);
            used.Parameters.AddWithValue("c", body.Canal!);
            await used.ExecuteNonQueryAsync(ct);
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

        await tx.CommitAsync(ct);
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

    private static IResult CodigoInvalido() =>
        Problems.Of(StatusCodes.Status400BadRequest, "codigo_invalido", "Código inválido ou vencido. Peça outro.");
}
