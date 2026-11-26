namespace Sanduleak.Core.Modules.Ingestion.Contracts;

/// <summary>Resultado do envio ao módulo (contrato, seção 8.2): protocolo, ocupado ou falha com o código do erro.</summary>
public abstract record SendOutcome
{
    public sealed record Accepted(string Protocol) : SendOutcome;

    public sealed record Busy : SendOutcome;

    /// <summary>Módulo fora do ar: conexão recusada ou prazo vencido.</summary>
    public sealed record Unavailable : SendOutcome;

    public sealed record Failed(int Status, string? Code) : SendOutcome;
}

/// <summary>O que o modelo copiou da página, sem mexer (8.3): a referência é a do laboratório, como impressa.</summary>
public sealed record IngestionPrinted(string? Exame, string? Valor, string? Unidade, string? Referencia);

public sealed record IngestionItem(
    int Ordem, IngestionPrinted Impresso, string? ExameId, decimal? Valor, string? Unidade,
    decimal? ValorPadrao, string? UnidadePadrao, string Situacao, IReadOnlyList<string> Motivos, IReadOnlyList<string> Ajustes);

public sealed record IngestionPage(int Numero, string Estado, bool Endireitada, IReadOnlyList<IngestionItem> Itens);

public sealed record IngestionCollectedDate(DateOnly? Valor, string Situacao, IReadOnlyList<string> Motivos);

public sealed record IngestionDocument(
    int Paginas, string? Laboratorio, string? Paciente, IngestionCollectedDate? DataColeta, DateOnly? DataLiberacao);

/// <summary>Resposta de GET /leituras/{protocolo}. Campo desconhecido é ignorado (8.2).</summary>
public sealed record IngestionQuery(
    string Protocolo, string Estado, string? Recusa, IReadOnlyDictionary<string, string> Versoes,
    IngestionDocument? Documento, IReadOnlyList<IngestionPage>? Paginas);

public sealed record CatalogExam(string Id, string Nome, string Grupo, string UnidadePadrao, int CasasDecimais);

public sealed record IngestionCatalog(string Versao, IReadOnlyDictionary<string, string> Grupos, IReadOnlyList<CatalogExam> Exames);

/// <summary>
/// As chamadas do contrato que o back usa. O back nunca abre o arquivo: repassa os bytes com a Conta opaca,
/// consulta o andamento e busca imagens e cópia limpa para a tela.
/// </summary>
public interface IIngestionClient
{
    Task<SendOutcome> SendAsync(Stream pdf, long length, string account, CancellationToken ct);

    /// <summary>Nulo quando o módulo não conhece o protocolo (404).</summary>
    Task<IngestionQuery?> QueryAsync(string protocol, CancellationToken ct);

    Task<byte[]?> GetPageImageAsync(string protocol, int page, CancellationToken ct);

    Task<byte[]?> GetCleanCopyAsync(string protocol, CancellationToken ct);

    Task<IngestionCatalog> GetCatalogAsync(CancellationToken ct);
}

/// <summary>O catálogo do lado da IA (fonte com versão, 8.8), guardado por uma hora ou até mudar a versão.</summary>
public interface ICatalogCache
{
    Task<IngestionCatalog> GetAsync(string? expectedVersion, CancellationToken ct);
}

public static class IngestionStates
{
    public static readonly string[] Documento = ["recebido", "abrindo", "aguardando_leitura", "lendo", "pronto", "recusado"];
    public static readonly string[] ComDocumento = ["aguardando_leitura", "lendo", "pronto"];
    public static readonly string[] Pagina = ["aguardando", "lendo", "pronta", "falhou"];

    public static readonly string[] Recusas =
    [
        "grande_demais", "tipo_nao_aceito", "fora_da_lista_de_ficticios", "limite_diario", "senha_de_abertura",
        "paginas_demais", "pagina_grande_demais", "nao_abriu", "tempo_esgotado", "memoria_esgotada",
    ];
}
