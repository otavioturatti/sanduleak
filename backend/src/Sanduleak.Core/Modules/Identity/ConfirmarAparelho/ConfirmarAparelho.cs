using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Configuration;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.ConfirmarAparelho;

public sealed record ConfirmarAparelhoRequest(string? Token, string? DeviceId, string? Codigo, bool? DispositivoCompartilhado);

/// <summary>
/// POST /auth/device/confirm (D40, D66): confere o código de 6 dígitos do aparelho novo. No máximo 5 tentativas;
/// na quinta errada o código morre. Certo: o token do link é consumido, a sessão abre e o aparelho fica confiável.
/// </summary>
public static class ConfirmarAparelho
{
    private const int MaxTentativas = 5;

    public static async Task<IResult> Handle(
        ConfirmarAparelhoRequest body, HttpContext http, AppDbContext db, TimeProvider clock, IAuditLog audit,
        IConfiguration config, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        if (string.IsNullOrEmpty(body.Token) || body.DeviceId is null || !ConfirmarLink.ConfirmarLink.DeviceFormat().IsMatch(body.DeviceId))
        {
            return ConfirmarLink.ConfirmarLink.Invalido();
        }

        var now = clock.GetUtcNow();
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        byte[] stored;
        int attempts;
        await using (var find = await db.CommandAsync("""
            select code_hash, attempts from identity.device_codes
            where token_hash = @h and device_id = @dev and used_at is null and expires_at > @now
            for update
            """, ct))
        {
            find.Parameters.AddWithValue("h", Secrets.Hash(body.Token));
            find.Parameters.AddWithValue("dev", body.DeviceId);
            find.Parameters.AddWithValue("now", now);
            await using var r = await find.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct) || r.GetInt32(1) >= MaxTentativas)
            {
                return CodigoInvalido();
            }

            stored = (byte[])r[0];
            attempts = r.GetInt32(1);
        }

        if (!Secrets.CodeMatches(body.Token, body.Codigo, stored))
        {
            await using var fail = await db.CommandAsync(
                "update identity.device_codes set attempts = @a where token_hash = @h and device_id = @dev", ct);
            fail.Parameters.AddWithValue("a", attempts + 1);
            fail.Parameters.AddWithValue("h", Secrets.Hash(body.Token));
            fail.Parameters.AddWithValue("dev", body.DeviceId);
            await fail.ExecuteNonQueryAsync(ct);
            await tx.CommitAsync(ct);
            return CodigoInvalido();
        }

        string email;
        string phone;
        await using (var token = await db.CommandAsync("""
            update identity.login_tokens set used_at = @now where token_hash = @h and used_at is null and expires_at > @now
            returning email, phone
            """, ct))
        {
            token.Parameters.AddWithValue("h", Secrets.Hash(body.Token));
            token.Parameters.AddWithValue("now", now);
            await using var r = await token.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct))
            {
                return ConfirmarLink.ConfirmarLink.Invalido();
            }

            email = r.GetString(0);
            phone = r.GetString(1);
        }

        await using (var used = await db.CommandAsync(
            "update identity.device_codes set used_at = @now where token_hash = @h and device_id = @dev", ct))
        {
            used.Parameters.AddWithValue("now", now);
            used.Parameters.AddWithValue("h", Secrets.Hash(body.Token));
            used.Parameters.AddWithValue("dev", body.DeviceId);
            await used.ExecuteNonQueryAsync(ct);
        }

        var user = await SessionIssuer.FindOrCreateUserAsync(db, email, phone, now, ct);
        await SessionIssuer.IssueAsync(http!, db, audit, config, user, body.DeviceId, body.DispositivoCompartilhado ?? false, now, ct);
        await tx.CommitAsync(ct);
        return Results.NoContent();
    }

    private static IResult CodigoInvalido() =>
        Problems.Of(StatusCodes.Status400BadRequest, "codigo_invalido", "Código inválido ou vencido. Peça outro link.");
}
