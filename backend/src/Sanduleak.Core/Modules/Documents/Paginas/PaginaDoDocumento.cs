using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Documents.Contracts;
using Sanduleak.Core.Modules.Exams.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Documents.Paginas;

/// <summary>
/// GET /documents/{documentId}/pages/{n}: a imagem da página da cópia limpa, buscada no módulo e entregue pela
/// própria API, com registro e sem cache (v3, seção 12). Nunca link direto. Antes de o motor abrir: 404 sem chamá-lo.
/// Além de quem enviou ou de quem a família liberou, também vê: quem está habilitado a confirmar este documento
/// especificamente (mesma condição de DecidirLeitura.CanConfirm), e o profissional nível tudo no laudo da família
/// (CopiaLimpa "próprio ou liberado" conta o laudo da família como liberado, pedido de 28/11/2026). Isso não
/// relaxa a regra geral de CopiaLimpa para todo ProfissionalTudo em laudo de outro profissional.
/// </summary>
public static class PaginaDoDocumento
{
    private static readonly string[] ComImagem =
    [
        "aguardando_leitura", "lendo", "aguardando_conferencia", "sem_leitura_automatica", "conferido", "nao_confirmado",
    ];

    public static async Task<IResult> Handle(
        Guid documentId, int n, HttpContext http, AppDbContext db, IAccessPolicy policy, IIngestionClient ingestion, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        string protocol;
        Guid uploadedBy;
        bool liberado;
        bool validatedByUser;
        bool familyDocument;
        // Liberado (D23): a família liberou o documento completo para esta pessoa e não desfez.
        await using (var cmd = await db.CommandAsync($"""
            select d.ingestion_protocol, d.status, d.uploaded_by,
                   exists (select 1 from access.document_releases r
                           where r.document_id = d.id and r.grantee_id = @u and r.undone_at is null),
                   {FamilyValidation.ValidatedByUserSql}, d.source = 'familia'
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

            protocol = r.GetString(0);
            uploadedBy = r.GetGuid(2);
            liberado = r.GetBoolean(3);
            validatedByUser = r.GetBoolean(4);
            familyDocument = r.GetBoolean(5);
        }

        var own = uploadedBy == user.Value;
        var permission = http.GetAccessDecision().Permission;
        if ((permission == Permission.SoProprios && !own)
            || (permission == Permission.ProprioOuLiberado && !own && !liberado && !familyDocument))
        {
            // Fora do escopo do reader acima: a decisão roda outro comando na mesma conexão.
            var confirmarLeitura = await policy.DecideAsync(user, http.GetChild(), ChildAction.ConfirmarLeitura, ct);
            if (!ConfirmationPolicy.CanConfirm(confirmarLeitura.Permission, uploadedBy, user, validatedByUser))
            {
                return Problems.NotFound();
            }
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
