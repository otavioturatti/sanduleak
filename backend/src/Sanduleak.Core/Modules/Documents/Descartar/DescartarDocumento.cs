using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Documents.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Documents.Descartar;

/// <summary>
/// POST /documents/{documentId}/discard: quem enviou o documento, ou a família (mesmo que não tenha enviado, para o
/// caso de o documento ter sido associado à criança errada por engano), descarta um documento ainda não confirmado.
/// Nunca DELETE físico: o documento vira o estado terminal "descartado" (DocumentStateMachine), nunca a partir de
/// "conferido", nem com alguma página já confirmada, nem com registro à mão (409 pagina_ja_confirmada, o mesmo
/// código da confirmação de página). A trilha de acesso sai automática, pelo RequireChild (barreira 1), na mesma
/// transação. Depois de descartado, o documento deixa de existir para quem olha (404 nas demais rotas).
/// </summary>
public static class DescartarDocumento
{
    public static async Task<IResult> Handle(Guid documentId, HttpContext http, AppDbContext db, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        Guid uploadedBy;
        DocumentStatus status;
        bool anyPageConfirmed;
        bool hasManualEntry;
        await using (var cmd = await db.CommandAsync("""
            select d.uploaded_by, d.status,
                   exists (select 1 from documents.pages p where p.document_id = d.id and p.confirmed_at is not null),
                   exists (select 1 from timeline.entries e where e.document_id = d.id)
            from documents.documents d where d.id = @d for update of d
            """, ct))
        {
            cmd.Parameters.AddWithValue("d", documentId);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct))
            {
                return Problems.NotFound();
            }

            uploadedBy = r.GetGuid(0);
            status = DocumentStatuses.Parse(r.GetString(1));
            anyPageConfirmed = r.GetBoolean(2);
            hasManualEntry = r.GetBoolean(3);
        }

        if (http.GetAccessDecision().Permission == Permission.SoProprios && uploadedBy != user.Value)
        {
            return Problems.NotFound();
        }

        if (!DocumentStateMachine.CanMove(status, DocumentStatus.Descartado) || anyPageConfirmed || hasManualEntry)
        {
            return Problems.Of(StatusCodes.Status409Conflict, "pagina_ja_confirmada",
                "Esse documento já tem página confirmada, ou registro à mão: não pode ser descartado.");
        }

        await using var update = await db.CommandAsync(
            "update documents.documents set status = 'descartado', updated_at = @now where id = @d", ct);
        update.Parameters.AddWithValue("now", clock.GetUtcNow());
        update.Parameters.AddWithValue("d", documentId);
        // A política do banco (documents_update, documents_update_discard_by_guardian) é quem decide quem pode
        // mesmo: se nenhuma linha mudou, a pessoa não tinha o direito e a resposta não pode dizer que descartou.
        if (await update.ExecuteNonQueryAsync(ct) == 0)
        {
            return Problems.NotFound();
        }

        return Results.NoContent();
    }
}
