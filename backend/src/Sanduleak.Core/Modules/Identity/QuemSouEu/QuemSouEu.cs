using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.QuemSouEu;

public sealed record QuemSouEuResponse(Guid UserId, string TipoDeConta, string? Nome, bool Verificado);

/// <summary>
/// GET /me: id, tipo de conta, nome e se tem selo válido do time (D64), lidos da sessão atual. Nada de outra pessoa.
/// </summary>
public static class QuemSouEu
{
    public static async Task<IResult> Handle(HttpContext http, AppDbContext db, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        await using var cmd = await db.CommandAsync("""
            select display_name, kind, exists (select 1 from identity.verifications v where v.user_id = u.id and v.valid_until > now())
            from identity.users u where u.id = @u
            """, ct);
        cmd.Parameters.AddWithValue("u", user.Value);
        await using var r = await cmd.ExecuteReaderAsync(ct);
        if (!await r.ReadAsync(ct))
        {
            return Problems.NotFound();
        }

        return Results.Ok(new QuemSouEuResponse(user.Value, r.GetString(1), r.IsDBNull(0) ? null : r.GetString(0), r.GetBoolean(2)));
    }
}
