using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Documents.Validar;

/// <summary>
/// POST /documents/{documentId}/validate (D17): o profissional com nível tudo valida o documento enviado pela família.
/// Com isso ganha o direito de decidir e confirmar as leituras dele; com o interruptor ligado, o documento passa a
/// mostrar leituras. Outros perfis: 404. Documento de profissional: 409. Validar de novo não muda nada.
/// </summary>
public static class ValidarDocumento
{
    public static async Task<IResult> Handle(
        Guid documentId, HttpContext http, AppDbContext db, IAuditLog audit, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(audit);
        if (http.GetAccessDecision().Profile != AccessProfile.ProfissionalTudo)
        {
            return Problems.NotFound();
        }

        var user = http.User.GetUserId()!.Value;
        await using (var cmd = await db.CommandAsync("select source from documents.documents where id = @d", ct))
        {
            cmd.Parameters.AddWithValue("d", documentId);
            var source = await cmd.ExecuteScalarAsync(ct) as string;
            if (source is null)
            {
                return Problems.NotFound();
            }

            if (source != "familia")
            {
                return Problems.Of(StatusCodes.Status409Conflict, "documento_de_profissional", "Só documento enviado pela família é validado.");
            }
        }

        await using (var insert = await db.CommandAsync("""
            insert into documents.validations (document_id, validated_by, validated_at) values (@d, @u, @now)
            on conflict (document_id, validated_by) do nothing
            """, ct))
        {
            insert.Parameters.AddWithValue("d", documentId);
            insert.Parameters.AddWithValue("u", user.Value);
            insert.Parameters.AddWithValue("now", clock.GetUtcNow());
            await insert.ExecuteNonQueryAsync(ct);
        }

        await audit.RecordAsync(new AuditEntry(user, http.GetChild(), "documento.validar", documentId.ToString(), AuditResult.Permitido), ct);
        return Results.NoContent();
    }
}
