namespace Sanduleak.Core.Modules.Ingestion.Contracts;

/// <summary>
/// Confere a resposta antes de qualquer gravação (R06: a resposta da leitura é dado, nunca comando):
/// estados e recusas das listas da seção 8.4, itens só em página pronta, invariantes de aceitar e confirmar.
/// </summary>
public static class IngestionQueryValidator
{
    public static bool IsValid(IngestionQuery query)
    {
        ArgumentNullException.ThrowIfNull(query);
        if (!IngestionStates.Documento.Contains(query.Estado) || query.Versoes is null)
        {
            return false;
        }

        if ((query.Estado == "recusado") != (query.Recusa is not null)
            || (query.Recusa is not null && !IngestionStates.Recusas.Contains(query.Recusa)))
        {
            return false;
        }

        var comDocumento = IngestionStates.ComDocumento.Contains(query.Estado);
        if (!comDocumento)
        {
            return query.Paginas is null && query.Documento is null;
        }

        if (query.Paginas is null || query.Documento is null || query.Documento.Paginas != query.Paginas.Count
            || query.Paginas.Count is < 1 or > 100)
        {
            return false;
        }

        for (var i = 0; i < query.Paginas.Count; i++)
        {
            var page = query.Paginas[i];
            if (page.Numero != i + 1 || !IngestionStates.Pagina.Contains(page.Estado) || page.Itens is null
                || (page.Estado != "pronta" && page.Itens.Count > 0) || !page.Itens.All(ItemValid))
            {
                return false;
            }
        }

        return query.Estado != "pronto" || query.Paginas.All(p => p.Estado is "pronta" or "falhou");
    }

    private static bool ItemValid(IngestionItem item) => item.Situacao switch
    {
        "aceitar" => item.Motivos is { Count: 0 } && item.ExameId is not null && item.Valor is not null
            && item.ValorPadrao is not null && !string.IsNullOrEmpty(item.UnidadePadrao),
        "confirmar" => item.Motivos is { Count: > 0 } && item.ValorPadrao is null == item.UnidadePadrao is null,
        _ => false,
    } && item.Impresso is not null && item.Ordem >= 1;
}
