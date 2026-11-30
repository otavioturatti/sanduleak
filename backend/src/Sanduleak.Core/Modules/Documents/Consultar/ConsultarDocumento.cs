using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Documents.Contracts;
using Sanduleak.Core.Modules.Exams.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Documents.Consultar;

public sealed record PaginaDto(int Numero, string Estado, bool Confirmada);

public sealed record CabecalhoDto(string? Laboratorio, DateOnly? DataColeta, string? SituacaoDataColeta, DateOnly? DataLiberacao);

public sealed record DocumentoResponse(
    Guid DocumentId, string Status, string? Recusa, int? TotalDePaginas, IReadOnlyList<PaginaDto> Paginas, CabecalhoDto? Cabecalho,
    DateTimeOffset EnviadoEm, string Origem, bool PodeConferir, bool PodeAbrir, bool PodeBaixar, bool PodeDescartar, bool EnviadoPorVoce);

/// <summary>
/// GET /documents/{documentId}: a situação, página por página, de onde o documento veio (origem, laboratório e
/// coleta) e o que a própria pessoa pode fazer com ele (reaproveitando a matriz e a regra de DecidirLeitura.CanConfirm,
/// nunca a lista de todos que podem). A RLS já esconde o que a pessoa não vê. Descartado: 404, como se não existisse
/// mais (o registro em si continua no banco, só não aparece).
/// </summary>
public static class ConsultarDocumento
{
    public static async Task<IResult> Handle(Guid documentId, HttpContext http, AppDbContext db, IAccessPolicy policy, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        DocumentoResponse? doc = null;
        Guid uploadedBy = default;
        var validatedByUser = false;
        var liberado = false;
        await using (var cmd = await db.CommandAsync($"""
            select d.status, d.recusa, d.pages, d.created_at, h.lab_name, h.collected_at, h.collected_situation, h.released_at,
                   h.document_id is not null, d.source, d.uploaded_by, {FamilyValidation.ValidatedByUserSql},
                   exists (select 1 from access.document_releases r
                           where r.document_id = d.id and r.grantee_id = @u and r.undone_at is null)
            from documents.documents d left join documents.headers h on h.document_id = d.id
            where d.id = @d
            """, ct))
        {
            cmd.Parameters.AddWithValue("d", documentId);
            cmd.Parameters.AddWithValue("u", user.Value);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            if (await r.ReadAsync(ct) && r.GetString(0) != "descartado")
            {
                var header = r.GetBoolean(8)
                    ? new CabecalhoDto(r.IsDBNull(4) ? null : r.GetString(4),
                        r.IsDBNull(5) ? null : DateOnly.FromDateTime(r.GetDateTime(5)),
                        r.IsDBNull(6) ? null : r.GetString(6),
                        r.IsDBNull(7) ? null : DateOnly.FromDateTime(r.GetDateTime(7)))
                    : null;
                uploadedBy = r.GetGuid(10);
                validatedByUser = r.GetBoolean(11);
                liberado = r.GetBoolean(12);
                doc = new DocumentoResponse(documentId, r.GetString(0), r.IsDBNull(1) ? null : r.GetString(1),
                    r.IsDBNull(2) ? null : r.GetInt32(2), [], header, new DateTimeOffset(r.GetDateTime(3), TimeSpan.Zero),
                    r.GetString(9), PodeConferir: false, PodeAbrir: false, PodeBaixar: false, PodeDescartar: false,
                    EnviadoPorVoce: uploadedBy == user.Value);
            }
        }

        if (doc is null)
        {
            return Problems.NotFound();
        }

        var pages = new List<PaginaDto>();
        await using (var cmd = await db.CommandAsync(
            "select number, module_state, confirmed_at is not null from documents.pages where document_id = @d order by number", ct))
        {
            cmd.Parameters.AddWithValue("d", documentId);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                pages.Add(new PaginaDto(r.GetInt32(0), r.GetString(1), r.GetBoolean(2)));
            }
        }

        var own = uploadedBy == user.Value;
        var confirmarLeitura = await policy.DecideAsync(user, http.GetChild(), ChildAction.ConfirmarLeitura, ct);
        var podeConferir = ConfirmationPolicy.CanConfirm(confirmarLeitura.Permission, uploadedBy, user, validatedByUser);
        var abrirPermission = (await policy.DecideAsync(user, http.GetChild(), ChildAction.CopiaLimpa, ct)).Permission;
        var podeAbrir = abrirPermission == Permission.Sim || (abrirPermission == Permission.SoProprios && own)
            || (abrirPermission == Permission.ProprioOuLiberado && (own || liberado)) || podeConferir;
        var baixarPermission = (await policy.DecideAsync(user, http.GetChild(), ChildAction.Baixar, ct)).Permission;
        var podeBaixar = baixarPermission == Permission.Sim || (baixarPermission is Permission.SoProprios or Permission.ProprioOuLiberado && own);
        var descartarPermission = (await policy.DecideAsync(user, http.GetChild(), ChildAction.DescartarDocumento, ct)).Permission;
        var podeDescartar = descartarPermission == Permission.Sim || (descartarPermission == Permission.SoProprios && own);
        return Results.Ok(doc with
        {
            Paginas = pages,
            PodeConferir = podeConferir,
            PodeAbrir = podeAbrir,
            PodeBaixar = podeBaixar,
            PodeDescartar = podeDescartar,
        });
    }
}
