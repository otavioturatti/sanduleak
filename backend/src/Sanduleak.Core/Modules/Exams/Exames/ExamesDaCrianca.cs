using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Exams.Exames;

public sealed record UltimoValorDto(decimal Valor, DateOnly DataColeta);

public sealed record PontoPequenoDto(DateOnly DataColeta, decimal Valor);

public sealed record ExameItemDto(
    string ExameId, string? Nome, string? Grupo, string? Unidade, UltimoValorDto Ultimo, int Coletas, int? CasasDecimais,
    IReadOnlyList<PontoPequenoDto> Pontos);

public sealed record ExamesResponse(IReadOnlyList<ExameItemDto> Items);

/// <summary>
/// GET /children/{childId}/exams: cada exame com o último valor confirmado, quantas coletas e os pontos do
/// gráfico pequeno, em ordem de coleta, para a tela não pedir uma série por exame (D16, D22). Nada de "alto" ou
/// "baixo" (D78, D96).
/// </summary>
public static class ExamesDaCrianca
{
    public static async Task<IResult> Handle(Guid childId, AppDbContext db, ICatalogCache catalog, CancellationToken ct)
    {
        var exams = (await catalog.GetAsync(null, ct)).Exames.ToDictionary(e => e.Id);
        var pointsByCode = new Dictionary<string, List<PontoPequenoDto>>();
        await using (var cmd = await db.CommandAsync("""
            select exam_code, value, collected_at from exams.results
            where child_id = @c and not exists (select 1 from exams.results s where s.supersedes_id = exams.results.id)
            order by exam_code, collected_at, confirmed_at
            """, ct))
        {
            cmd.Parameters.AddWithValue("c", childId);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                var code = r.GetString(0);
                var exam = exams.GetValueOrDefault(code);
                var value = exam is null ? r.GetDecimal(1) : Math.Round(r.GetDecimal(1), exam.CasasDecimais, MidpointRounding.AwayFromZero);
                if (!pointsByCode.TryGetValue(code, out var list))
                {
                    pointsByCode[code] = list = [];
                }

                list.Add(new PontoPequenoDto(DateOnly.FromDateTime(r.GetDateTime(2)), value));
            }
        }

        var items = new List<ExameItemDto>();
        await using (var cmd = await db.CommandAsync("""
            select distinct on (r.exam_code) r.exam_code, r.value, r.collected_at, r.unit
            from exams.results r
            where r.child_id = @c and not exists (select 1 from exams.results s where s.supersedes_id = r.id)
            order by r.exam_code, r.collected_at desc, r.confirmed_at desc
            """, ct))
        {
            cmd.Parameters.AddWithValue("c", childId);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                var code = r.GetString(0);
                var exam = exams.GetValueOrDefault(code);
                var value = exam is null ? r.GetDecimal(1) : Math.Round(r.GetDecimal(1), exam.CasasDecimais, MidpointRounding.AwayFromZero);
                var points = pointsByCode.GetValueOrDefault(code, []);
                items.Add(new ExameItemDto(code, exam?.Nome, exam?.Grupo, exam?.UnidadePadrao ?? (r.IsDBNull(3) ? null : r.GetString(3)),
                    new UltimoValorDto(value, DateOnly.FromDateTime(r.GetDateTime(2))), points.Count, exam?.CasasDecimais, points));
            }
        }

        return Results.Ok(new ExamesResponse(items));
    }
}
