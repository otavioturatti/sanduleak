using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Documents.Paginas;

/// <summary>
/// GET /documents/{documentId}/pages/{n}: a imagem da página da cópia limpa, buscada no módulo e entregue pela
/// própria API, com registro e sem cache (v3, seção 12). Nunca link direto. Antes de o motor abrir: 404 sem chamá-lo.
/// </summary>
public static class PaginaDoDocumento
{
    private static readonly string[] ComImagem =
    [
        "aguardando_leitura", "lendo", "aguardando_conferencia", "sem_leitura_automatica", "conferido", "nao_confirmado",
    ];

    public static async Task<IResult> Handle(
        Guid documentId, int n, HttpContext http, AppDbContext db, IIngestionClient ingestion, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        string protocol;
        // Liberado (D23): a família liberou o documento completo para esta pessoa e não desfez.
        await using (var cmd = await db.CommandAsync("""
            select d.ingestion_protocol, d.status, d.uploaded_by,
                   exists (select 1 from access.document_releases r
                           where r.document_id = d.id and r.grantee_id = @u and r.undone_at is null)
            from documents.documents d where d.id = @d
            """, ct))
        {
            cmd.Parameters.AddWithValue("d", documentId);
            cmd.Parameters.AddWithValue("u", user.Value);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct) || !ComImagem.Contains(r.GetString(1)))
            {
                return Problems.NotFound();
            }

            var own = r.GetGuid(2) == user.Value;
            var permission = http.GetAccessDecision().Permission;
            if ((permission == Permission.SoProprios && !own) || (permission == Permission.ProprioOuLiberado && !own && !r.GetBoolean(3)))
            {
                return Problems.NotFound();
            }

            protocol = r.GetString(0);
        }

        var image = await ingestion.GetPageImageAsync(protocol, n, ct);
        if (image is null)
        {
            return Problems.NotFound();
        }

        http.Response.Headers.CacheControl = "no-store";
        return Results.File(image, "image/png");
    }
}
