using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Documents.Consultar;

public sealed record PaginaDto(int Numero, string Estado, bool Confirmada);

public sealed record CabecalhoDto(string? Laboratorio, DateOnly? DataColeta, string? SituacaoDataColeta, DateOnly? DataLiberacao);

public sealed record DocumentoResponse(
    Guid DocumentId, string Status, string? Recusa, int? TotalDePaginas, IReadOnlyList<PaginaDto> Paginas, CabecalhoDto? Cabecalho,
    DateTimeOffset EnviadoEm);

/// <summary>GET /documents/{documentId}: a situação, página por página. A RLS já esconde o que a pessoa não vê.</summary>
public static class ConsultarDocumento
{
    public static async Task<IResult> Handle(Guid documentId, AppDbContext db, CancellationToken ct)
    {
        DocumentoResponse? doc = null;
        await using (var cmd = await db.CommandAsync("""
            select d.status, d.recusa, d.pages, d.created_at, h.lab_name, h.collected_at, h.collected_situation, h.released_at,
                   h.document_id is not null
            from documents.documents d left join documents.headers h on h.document_id = d.id
            where d.id = @d
            """, ct))
        {
            cmd.Parameters.AddWithValue("d", documentId);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            if (await r.ReadAsync(ct))
            {
                var header = r.GetBoolean(8)
                    ? new CabecalhoDto(r.IsDBNull(4) ? null : r.GetString(4),
                        r.IsDBNull(5) ? null : DateOnly.FromDateTime(r.GetDateTime(5)),
                        r.IsDBNull(6) ? null : r.GetString(6),
                        r.IsDBNull(7) ? null : DateOnly.FromDateTime(r.GetDateTime(7)))
                    : null;
                doc = new DocumentoResponse(documentId, r.GetString(0), r.IsDBNull(1) ? null : r.GetString(1),
                    r.IsDBNull(2) ? null : r.GetInt32(2), [], header, new DateTimeOffset(r.GetDateTime(3), TimeSpan.Zero));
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

        return Results.Ok(doc with { Paginas = pages });
    }
}
