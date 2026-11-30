using System.Globalization;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Documents.Contracts;
using Microsoft.Extensions.Configuration;
using Sanduleak.Core.Modules.Exams.Decidir;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Exams.Leituras;

/// <summary>Confere o nome impresso no laudo com o da criança (Pipeline da ingestão, passo 5): só avisa, não decide.</summary>
public static class PatientName
{
    public static bool? Matches(string? printed, string? childName) =>
        printed is null || childName is null ? null : Normalize(printed) == Normalize(childName);

    private static string Normalize(string text)
    {
        var decomposed = text.Normalize(NormalizationForm.FormD);
        var builder = new StringBuilder(decomposed.Length);
        foreach (var c in decomposed.Where(c => CharUnicodeInfo.GetUnicodeCategory(c) != UnicodeCategory.NonSpacingMark))
        {
            builder.Append(char.ToLowerInvariant(c));
        }

        return string.Join(' ', builder.ToString().Split(' ', StringSplitOptions.RemoveEmptyEntries));
    }
}

public sealed record ImpressoDto(string? Exame, string? Valor, string? Unidade, string? Referencia);

public sealed record LeituraDto(
    Guid ReadingId, int Ordem, ImpressoDto Impresso, string? ExameId, string? ExameNome, decimal? Valor, string? Unidade,
    decimal? ValorPadrao, string? UnidadePadrao, string Situacao, IReadOnlyList<string> Motivos, string? Decisao, decimal? ValorCorrigido);

public sealed record PaginaDeLeiturasDto(int Numero, string Estado, bool Confirmada, IReadOnlyList<LeituraDto> Itens);

public sealed record DataColetaDto(DateOnly? Valor, string? Situacao, IReadOnlyList<string> Motivos);

public sealed record LeiturasResponse(bool? NomeConfere, DataColetaDto? DataColeta, IReadOnlyList<PaginaDeLeiturasDto> Paginas);

/// <summary>
/// GET /documents/{documentId}/readings: os itens lidos, com o texto impresso, a situação e os motivos (contrato 8.3).
/// Nada de "alterado", "alto" ou "baixo" (D78, D96): a referência sai como texto impresso.
/// Quem tem "só os próprios" (essencial e revogado) vê as leituras do documento que pode confirmar.
/// </summary>
public static class LeiturasDoDocumento
{
    private static readonly JsonSerializerOptions PrintedJson = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };

    public static async Task<IResult> Handle(
        Guid documentId, HttpContext http, AppDbContext db, ICatalogCache catalog, IConfiguration config, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        string? childName;
        string? printedPatient;
        DataColetaDto? dataColeta;
        string? catalogVersion;
        // A criança vem por left join: o autor revogado (D69) não a vê mais, e sem o nome nomeConfere sai nulo.
        await using (var head = await db.CommandAsync($"""
            select c.name, h.printed_patient, h.collected_at, h.collected_situation, h.collected_reasons, d.versions->>'catalogo',
                   {FamilyValidation.NotValidatedSql}, d.status, d.uploaded_by, {FamilyValidation.ValidatedByUserSql}
            from documents.documents d
            left join children.children c on c.id = d.child_id
            left join documents.headers h on h.document_id = d.id
            where d.id = @d
            """, ct))
        {
            head.Parameters.AddWithValue("d", documentId);
            head.Parameters.AddWithValue("u", user.Value);
            await using var r = await head.ExecuteReaderAsync(ct);
            // Interruptor ligado (D17): documento da família sem validação não mostra leituras.
            // Descartado: deixa de existir para quem olha (D68 não impede, o registro continua no banco).
            // "Só os próprios": quem pode confirmar o documento, a mesma regra da decisão e da confirmação.
            if (!await r.ReadAsync(ct) || (FamilyValidation.Required(config) && r.GetBoolean(6)) || r.GetString(7) == "descartado"
                || !DecidirLeitura.CanConfirm(http, r.GetGuid(8), user, r.GetBoolean(9)))
            {
                return Problems.NotFound();
            }

            childName = r.IsDBNull(0) ? null : r.GetString(0);
            printedPatient = r.IsDBNull(1) ? null : r.GetString(1);
            dataColeta = r.IsDBNull(3) ? null
                : new DataColetaDto(r.IsDBNull(2) ? null : DateOnly.FromDateTime(r.GetDateTime(2)), r.GetString(3), (string[])r[4]);
            catalogVersion = r.IsDBNull(5) ? null : r.GetString(5);
        }

        var exams = (await catalog.GetAsync(catalogVersion, ct)).Exames.ToDictionary(e => e.Id);
        var pages = new SortedDictionary<int, (string Estado, bool Confirmada, List<LeituraDto> Itens)>();
        await using (var pageCmd = await db.CommandAsync(
            "select number, module_state, confirmed_at is not null from documents.pages where document_id = @d", ct))
        {
            pageCmd.Parameters.AddWithValue("d", documentId);
            await using var r = await pageCmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                pages[r.GetInt32(0)] = (r.GetString(1), r.GetBoolean(2), []);
            }
        }

        await using (var items = await db.CommandAsync("""
            select r.id, r.page, r.ordem, r.printed, r.exam_code, r.value, r.unit, r.std_value, r.std_unit, r.situation, r.reasons,
                   x.decision, x.corrected_value
            from exams.readings r
            left join exams.decisions x on x.reading_id = r.id
            where r.document_id = @d order by r.page, r.ordem
            """, ct))
        {
            items.Parameters.AddWithValue("d", documentId);
            await using var r = await items.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                var code = r.IsDBNull(4) ? null : r.GetString(4);
                var item = new LeituraDto(
                    r.GetGuid(0), r.GetInt32(2), JsonSerializer.Deserialize<ImpressoDto>(r.GetString(3), PrintedJson)!,
                    code, code is not null && exams.TryGetValue(code, out var exam) ? exam.Nome : null,
                    r.IsDBNull(5) ? null : r.GetDecimal(5), r.IsDBNull(6) ? null : r.GetString(6),
                    r.IsDBNull(7) ? null : r.GetDecimal(7), SavedUnit(code, r.IsDBNull(8) ? null : r.GetString(8), exams),
                    r.GetString(9), (string[])r[10],
                    r.IsDBNull(11) ? null : r.GetString(11), r.IsDBNull(12) ? null : r.GetDecimal(12));
                if (pages.TryGetValue(r.GetInt32(1), out var page))
                {
                    page.Itens.Add(item);
                }
            }
        }

        return Results.Ok(new LeiturasResponse(
            PatientName.Matches(printedPatient, childName), dataColeta,
            [.. pages.Select(p => new PaginaDeLeiturasDto(p.Key, p.Value.Estado, p.Value.Confirmada, p.Value.Itens))]));
    }

    /// <summary>
    /// A unidade em que o valor do item entra na curva ao confirmar, a mesma conta do ConfirmarPagina: a padrão do
    /// catálogo da versão do documento; exame fora do catálogo fica com a do motor. Sai na resposta como unidadePadrao,
    /// também no item que o motor não converteu, porque o valor corrigido é gravado nela (achado R4-1).
    /// </summary>
    internal static string? SavedUnit(string? code, string? stdUnit, IReadOnlyDictionary<string, CatalogExam> exams) =>
        (code is not null && exams.TryGetValue(code, out var exam) ? exam.UnidadePadrao : null) ?? stdUnit;
}
