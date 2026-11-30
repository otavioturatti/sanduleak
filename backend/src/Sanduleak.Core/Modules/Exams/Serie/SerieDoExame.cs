using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Exams.Serie;

public sealed record PontoDto(DateOnly DataColeta, decimal Valor, string? Laboratorio, string? Referencia, Guid DocumentId, Guid EnviadoPor);

public sealed record SerieResponse(string ExameId, string? Nome, string? Unidade, int? CasasDecimais, IReadOnlyList<PontoDto> Pontos);

/// <summary>
/// GET /children/{childId}/exams/{code}/series: os pontos da curva em ordem de coleta, todos na unidade padrão,
/// com o laboratório e a referência impressa no laudo, como texto (8.3), e quem enviou o documento de origem (para
/// a tela não chamar de novo por ponto). Só o valor mais novo de cada correção (D29).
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
            select r.collected_at, r.value, r.lab_name, r.ref_text, r.document_id, d.uploaded_by
            from exams.results r join documents.documents d on d.id = r.document_id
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
                    r.IsDBNull(3) ? null : r.GetString(3), r.GetGuid(4), r.GetGuid(5)));
            }
        }

        return Results.Ok(new SerieResponse(code, exam?.Nome, exam?.UnidadePadrao, exam?.CasasDecimais, points));
    }
}

public sealed record SeriesResponse(IReadOnlyList<SerieResponse> Series);

/// <summary>
/// GET /children/{childId}/exams/series: os pontos de vários exames numa chamada só (todos, se "codes" não vier),
/// para a tela não gastar uma linha de trilha de acesso por exame (o RequireChild grava uma linha só, aqui como em
/// qualquer outra rota).
/// </summary>
public static class SeriesDoExame
{
    public static async Task<IResult> Handle(Guid childId, string? codes, AppDbContext db, ICatalogCache catalog, CancellationToken ct)
    {
        var wanted = codes is null
            ? null
            : codes.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Distinct(StringComparer.Ordinal).ToArray();
        if (wanted is { Length: 0 } || wanted?.Any(c => c.Length is < 1 or > 64) == true)
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", "Os códigos dos exames estão fora do formato.");
        }

        var exams = (await catalog.GetAsync(null, ct)).Exames.ToDictionary(e => e.Id);
        var pointsByCode = new Dictionary<string, List<PontoDto>>();
        await using (var cmd = await db.CommandAsync("""
            select r.exam_code, r.collected_at, r.value, r.lab_name, r.ref_text, r.document_id, d.uploaded_by
            from exams.results r join documents.documents d on d.id = r.document_id
            where r.child_id = @c and not exists (select 1 from exams.results s where s.supersedes_id = r.id)
              and (@all or r.exam_code = any(@codes))
            order by r.exam_code, r.collected_at, r.confirmed_at
            """, ct))
        {
            cmd.Parameters.AddWithValue("c", childId);
            cmd.Parameters.AddWithValue("all", wanted is null);
            cmd.Parameters.AddWithValue("codes", wanted ?? []);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                var code = r.GetString(0);
                var exam = exams.GetValueOrDefault(code);
                var value = exam is null ? r.GetDecimal(2) : Math.Round(r.GetDecimal(2), exam.CasasDecimais, MidpointRounding.AwayFromZero);
                if (!pointsByCode.TryGetValue(code, out var list))
                {
                    pointsByCode[code] = list = [];
                }

                list.Add(new PontoDto(DateOnly.FromDateTime(r.GetDateTime(1)), value, r.IsDBNull(3) ? null : r.GetString(3),
                    r.IsDBNull(4) ? null : r.GetString(4), r.GetGuid(5), r.GetGuid(6)));
            }
        }

        var series = pointsByCode
            .Select(kv => new SerieResponse(kv.Key, exams.GetValueOrDefault(kv.Key)?.Nome, exams.GetValueOrDefault(kv.Key)?.UnidadePadrao,
                exams.GetValueOrDefault(kv.Key)?.CasasDecimais, kv.Value))
            .OrderBy(s => s.ExameId, StringComparer.Ordinal)
            .ToList();
        return Results.Ok(new SeriesResponse(series));
    }
}
