using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Exams.Serie;

public sealed record PontoDto(DateOnly DataColeta, decimal Valor, string? Laboratorio, string? Referencia, Guid DocumentId);

public sealed record SerieResponse(string ExameId, string? Nome, string? Unidade, int? CasasDecimais, IReadOnlyList<PontoDto> Pontos);

/// <summary>
/// GET /children/{childId}/exams/{code}/series: os pontos da curva em ordem de coleta, todos na unidade padrão,
/// com o laboratório e a referência impressa no laudo, como texto (8.3). Só o valor mais novo de cada correção (D29).
/// </summary>
public static class SerieDoExame
{
    public static async Task<IResult> Handle(Guid childId, string code, AppDbContext db, ICatalogCache catalog, CancellationToken ct)
    {
        if (code.Length is < 1 or > 64)
        {
            return Problems.NotFound();
        }

        var exam = (await catalog.GetAsync(null, ct)).Exames.FirstOrDefault(e => e.Id == code);
        var points = new List<PontoDto>();
        await using (var cmd = await db.CommandAsync("""
            select r.collected_at, r.value, r.lab_name, r.ref_text, r.document_id
            from exams.results r
            where r.child_id = @c and r.exam_code = @code
              and not exists (select 1 from exams.results s where s.supersedes_id = r.id)
            order by r.collected_at, r.confirmed_at
            """, ct))
        {
            cmd.Parameters.AddWithValue("c", childId);
            cmd.Parameters.AddWithValue("code", code);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                var value = exam is null ? r.GetDecimal(1) : Math.Round(r.GetDecimal(1), exam.CasasDecimais, MidpointRounding.AwayFromZero);
                points.Add(new PontoDto(DateOnly.FromDateTime(r.GetDateTime(0)), value, r.IsDBNull(2) ? null : r.GetString(2),
                    r.IsDBNull(3) ? null : r.GetString(3), r.GetGuid(4)));
            }
        }

        return Results.Ok(new SerieResponse(code, exam?.Nome, exam?.UnidadePadrao, exam?.CasasDecimais, points));
    }
}
