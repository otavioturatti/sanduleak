using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Access.LiberarDocumento;

public sealed record LiberarRequest(Guid? GranteeId, bool Desfazer);

/// <summary>
/// POST /documents/{documentId}/release (D23): a família libera, ou desfaz, o documento completo para uma pessoa
/// com acesso ativo à criança. Cada liberação e cada desfazer fica na cadeia da criança.
/// </summary>
public static class LiberarDocumento
{
    public static async Task<IResult> Handle(
        Guid documentId, LiberarRequest body, HttpContext http, AppDbContext db, IAuditLog audit, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(audit);
        if (body.GranteeId is not { } grantee)
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", "Informe a pessoa.");
        }

        var child = http.GetChild();
        var user = http.User.GetUserId()!.Value;
        var now = clock.GetUtcNow();
        await using (var active = await db.CommandAsync("""
            select exists (select 1 from access.grants
                           where child_id = @c and grantee_id = @g and revoked_at is null and (expires_at is null or expires_at > @now))
            """, ct))
        {
            active.Parameters.AddWithValue("c", child.Value);
            active.Parameters.AddWithValue("g", grantee);
            active.Parameters.AddWithValue("now", now);
            if (!(bool)(await active.ExecuteScalarAsync(ct))!)
            {
                return Problems.NotFound();
            }
        }

        await using (var cmd = await db.CommandAsync(body.Desfazer
            ? """
              update access.document_releases set undone_by = @by, undone_at = @now
              where document_id = @d and grantee_id = @g and undone_at is null
              """
            : """
              insert into access.document_releases (id, document_id, child_id, grantee_id, released_by, released_at)
              values (@id, @d, @c, @g, @by, @now)
              on conflict (document_id, grantee_id) where undone_at is null do nothing
              """, ct))
        {
            cmd.Parameters.AddWithValue("id", Guid.CreateVersion7());
            cmd.Parameters.AddWithValue("d", documentId);
            cmd.Parameters.AddWithValue("c", child.Value);
            cmd.Parameters.AddWithValue("g", grantee);
            cmd.Parameters.AddWithValue("by", user.Value);
            cmd.Parameters.AddWithValue("now", now);
            await cmd.ExecuteNonQueryAsync(ct);
        }

        await audit.RecordAsync(new AuditEntry(user, child, body.Desfazer ? "documento.desfazer_liberacao" : "documento.liberar",
            documentId.ToString(), AuditResult.Permitido), ct);
        return Results.NoContent();
    }
}
