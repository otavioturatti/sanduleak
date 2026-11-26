using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Configuration;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.PedirLink;

public sealed record PedirLinkRequest(string? Email, string? Celular);

/// <summary>
/// POST /auth/link. Grava só o hash do token e manda o link na hora (D66). A resposta é a mesma
/// exista ou não a conta, e passado o limite por e-mail o pedido é aceito sem enviar nada.
/// </summary>
public static partial class PedirLink
{
    public static readonly TimeSpan Validade = TimeSpan.FromMinutes(15);
    private const int PedidosPorEmailPorMinuto = 5;

    public static async Task<IResult> Handle(
        PedirLinkRequest body, AppDbContext db, INotificationSender sender, TimeProvider clock,
        IConfiguration config, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(config);
        var email = ContactFormat.NormalizeEmail(body.Email);
        var celular = ContactFormat.NormalizePhone(body.Celular);
        if (email is null || celular is null)
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", "E-mail ou celular fora do formato.");
        }

        var now = clock.GetUtcNow();
        await using (var count = await db.CommandAsync(
            "select count(*) from identity.login_tokens where email = @e and created_at > @desde", ct))
        {
            count.Parameters.AddWithValue("e", email);
            count.Parameters.AddWithValue("desde", now.AddMinutes(-1));
            if ((long)(await count.ExecuteScalarAsync(ct))! >= PedidosPorEmailPorMinuto)
            {
                return Results.Accepted();
            }
        }

        var token = Secrets.NewToken();
        await using (var insert = await db.CommandAsync("""
            insert into identity.login_tokens (token_hash, email, phone, created_at, expires_at)
            values (@h, @e, @p, @now, @exp)
            """, ct))
        {
            insert.Parameters.AddWithValue("h", Secrets.Hash(token));
            insert.Parameters.AddWithValue("e", email);
            insert.Parameters.AddWithValue("p", celular);
            insert.Parameters.AddWithValue("now", now);
            insert.Parameters.AddWithValue("exp", now + Validade);
            await insert.ExecuteNonQueryAsync(ct);
        }

        // O token vai no fragmento (#): o navegador não o manda a servidor nenhum ao abrir a página.
        var origem = config["App:Origem"] ?? throw new InvalidOperationException("App:Origem não definida");
        var link = $"{origem.TrimEnd('/')}/entrar#t={token}";
        await sender.SendAsync(Channel.Email, email,
            Templates.Render(NotificationTemplate.LinkDeEntrada, new Dictionary<string, string> { ["link"] = link }), ct);
        return Results.Accepted();
    }
}
