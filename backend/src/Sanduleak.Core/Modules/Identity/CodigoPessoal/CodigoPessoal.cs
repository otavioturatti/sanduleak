using System.Security.Cryptography;
using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.CodigoPessoal;

/// <summary>
/// GET /me/personal-code: o código que o profissional, a escola ou o instrutor passa à família (8 caracteres sem
/// ambíguos). Só o hash fica no banco, então cada pedido gera um código novo e o anterior deixa de valer.
/// </summary>
public static class CodigoPessoal
{
    public const string Alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";

    public static async Task<IResult> Handle(HttpContext http, AppDbContext db, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        if (http.User.GetKind() is not (UserKind.Profissional or UserKind.Escola or UserKind.Instrutor))
        {
            return Problems.NotFound();
        }

        var user = http.User.GetUserId()!.Value;
        var code = new string(RandomNumberGenerator.GetItems(Alphabet.AsSpan(), 8));
        await using var upsert = await db.CommandAsync("""
            insert into identity.personal_codes (user_id, code_hash, created_at) values (@u, @h, @now)
            on conflict (user_id) do update set code_hash = excluded.code_hash, created_at = excluded.created_at
            """, ct);
        upsert.Parameters.AddWithValue("u", user.Value);
        upsert.Parameters.AddWithValue("h", Secrets.Hash(code));
        upsert.Parameters.AddWithValue("now", clock.GetUtcNow());
        await upsert.ExecuteNonQueryAsync(ct);
        return Results.Ok(new { codigo = code });
    }
}

/// <summary>Acha a pessoa pelo hash do código pessoal, na transação do pedido.</summary>
public sealed class PersonalCodeDirectory(AppDbContext db) : IPersonalCodeDirectory
{
    public async Task<(UserId User, UserKind Kind)?> FindAsync(string code, CancellationToken ct)
    {
        var normalized = code?.Trim().ToUpperInvariant().Replace("-", "", StringComparison.Ordinal);
        if (normalized is not { Length: 8 } || normalized.Any(c => !CodigoPessoal.Alphabet.Contains(c, StringComparison.Ordinal)))
        {
            return null;
        }

        await using var cmd = await db.CommandAsync("""
            select u.id, u.kind from identity.personal_codes p join identity.users u on u.id = p.user_id where p.code_hash = @h
            """, ct);
        cmd.Parameters.AddWithValue("h", Secrets.Hash(normalized));
        await using var r = await cmd.ExecuteReaderAsync(ct);
        return await r.ReadAsync(ct) ? (new UserId(r.GetGuid(0)), UserKinds.Parse(r.GetString(1))) : null;
    }
}
