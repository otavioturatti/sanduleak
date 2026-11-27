using System.Collections.Concurrent;
using Sanduleak.Core.Modules.Ingestion;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Xunit;

namespace Sanduleak.TestKit;

/// <summary>Respostas do contrato do motor (seção 8.3) montadas com o mínimo que cada teste precisa.</summary>
public static class IngestionQueryFactory
{
    public static readonly IReadOnlyDictionary<string, string> VersoesLeitura = new Dictionary<string, string>
    {
        ["modulo"] = "0.1.0",
        ["imagem_da_caixa"] = "0.1.0",
        ["isolamento"] = "microvm",
        ["leitura"] = "0.1.0",
        ["modelo"] = "Qwen/Qwen3.5-4B",
        ["pedido"] = "3",
        ["regras"] = "2",
        ["catalogo"] = "0.1.0",
    };

    public static IngestionItem Aceitar(int ordem, string exameId, decimal valor, string unidade = "g/dL", string? referencia = "11,5 a 15,5") =>
        new(ordem, new IngestionPrinted(exameId, valor.ToString(System.Globalization.CultureInfo.InvariantCulture), unidade, referencia),
            exameId, valor, unidade, valor, unidade, "aceitar", [], []);

    public static IngestionItem Confirmar(int ordem, string exameImpresso, string motivo, string? exameId = null, decimal? valor = 31m) =>
        new(ordem, new IngestionPrinted(exameImpresso, valor?.ToString(System.Globalization.CultureInfo.InvariantCulture), "U/L", "até 40"),
            exameId, valor, "U/L", null, null, "confirmar", [motivo], []);

    /// <summary>Exame reconhecido numa unidade que o motor não converte: sem valor nem unidade padrão.</summary>
    public static IngestionItem SemConversao(int ordem, string exameId, decimal valor, string unidade) =>
        new(ordem, new IngestionPrinted(exameId, valor.ToString(System.Globalization.CultureInfo.InvariantCulture), unidade, null),
            exameId, valor, unidade, null, null, "confirmar", ["sem_unidade_para_converter"], []);

    public static IngestionQuery Recebido(string p) => new(p, "recebido", null, new Dictionary<string, string> { ["modulo"] = "0.1.0" }, null, null);

    public static IngestionQuery Abrindo(string p) => Recebido(p) with { Estado = "abrindo" };

    public static IngestionQuery Recusado(string p, string recusa) => Recebido(p) with { Estado = "recusado", Recusa = recusa };

    public static IngestionQuery AguardandoLeitura(string p, int paginas = 1) =>
        new(p, "aguardando_leitura", null, VersoesLeitura, new IngestionDocument(paginas, null, null, null, null),
            [.. Enumerable.Range(1, paginas).Select(n => new IngestionPage(n, "aguardando", false, []))]);

    /// <summary>Documento pronto com uma página por lista de itens; lista nula vira página que falhou.</summary>
    public static IngestionQuery ProntoPages(string p, params IReadOnlyList<IngestionItem>?[] pages) =>
        new(p, "pronto", null, VersoesLeitura,
            new IngestionDocument(pages.Length, "Laboratório Aurora", "Criança Fictícia",
                new IngestionCollectedDate(new DateOnly(2026, 3, 14), "aceitar", []), new DateOnly(2026, 3, 15)),
            [.. pages.Select((items, i) => new IngestionPage(i + 1, items is null ? "falhou" : "pronta", false, items ?? []))]);

    public static IngestionQuery Pronto(string p, params IngestionItem[] items) => ProntoPages(p, items);
}

/// <summary>
/// Fake do módulo de ingestão (fronteira de rede). Cada protocolo tem uma sequência de consultas roteirizada;
/// a última se repete. Imagens e cópia limpa só existem a partir de aguardando_leitura, como no contrato.
/// </summary>
public sealed class FakeIngestion : IIngestionClient
{
    private readonly ConcurrentQueue<string> _nextProtocols = new();
    private readonly ConcurrentDictionary<string, Queue<IngestionQuery>> _scripts = new();
    private readonly ConcurrentDictionary<string, IngestionQuery> _last = new();
    private SendOutcome? _nextSendOutcome;

    public static readonly byte[] Png = [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 1, 2, 3];
    public static readonly byte[] CleanPdf = "%PDF-1.4 copia limpa ficticia"u8.ToArray();

    private int _sendCount;

    public int SendCount => _sendCount;

    public static string NewProtocol() => Guid.NewGuid().ToString();

    /// <summary>Roteiriza as consultas e faz o próximo envio devolver este protocolo.</summary>
    public string Script(params Func<string, IngestionQuery>[] sequence)
    {
        var p = Register(sequence);
        _nextProtocols.Enqueue(p);
        return p;
    }

    private string Register(Func<string, IngestionQuery>[] sequence)
    {
        var p = NewProtocol();
        _scripts[p] = new Queue<IngestionQuery>(sequence.Select(s => s(p)));
        return p;
    }

    public void FailNextSendWith(SendOutcome outcome) => _nextSendOutcome = outcome;

    private readonly ConcurrentDictionary<string, Exception> _broken = new();

    /// <summary>A consulta deste protocolo passa a lançar a exceção (motor fora do ar, JSON fora de forma).</summary>
    public void Break(string protocol, Exception error) => _broken[protocol] = error;

    public void Forget(string protocol)
    {
        _scripts.TryRemove(protocol, out _);
        _last.TryRemove(protocol, out _);
    }

    private Func<Task>? _duringNextSend;

    /// <summary>Roda dentro do próximo envio, enquanto o "motor" recebe o arquivo (para o teste olhar o banco nessa hora).</summary>
    public void DuringNextSend(Func<Task> probe) => _duringNextSend = probe;

    public async Task<SendOutcome> SendAsync(Stream pdf, long length, string account, CancellationToken ct)
    {
        Interlocked.Increment(ref _sendCount);
        if (Interlocked.Exchange(ref _duringNextSend, null) is { } probe)
        {
            await probe();
        }

        if (Interlocked.Exchange(ref _nextSendOutcome, null) is { } forced)
        {
            return forced;
        }

        var p = _nextProtocols.TryDequeue(out var scripted) ? scripted : Register([IngestionQueryFactory.Recebido]);
        return new SendOutcome.Accepted(p);
    }

    public Task<IngestionQuery?> QueryAsync(string protocol, CancellationToken ct)
    {
        if (_broken.TryGetValue(protocol, out var error))
        {
            return Task.FromException<IngestionQuery?>(error);
        }

        if (!_scripts.TryGetValue(protocol, out var queue))
        {
            return Task.FromResult<IngestionQuery?>(null);
        }

        lock (queue)
        {
            var next = queue.Count > 1 ? queue.Dequeue() : queue.Count == 1 ? queue.Peek() : _last[protocol];
            _last[protocol] = next;
            return Task.FromResult<IngestionQuery?>(next);
        }
    }

    public Task<byte[]?> GetPageImageAsync(string protocol, int page, CancellationToken ct) =>
        Task.FromResult(HasDocument(protocol) ? Png : null);

    private int _cleanCopyCount;

    /// <summary>Quantas vezes a cópia limpa foi pedida ao motor.</summary>
    public int CleanCopyCount => _cleanCopyCount;

    private Func<Task>? _duringNextCleanCopy;

    /// <summary>Roda dentro do próximo pedido de cópia limpa (para o teste olhar o banco nessa hora).</summary>
    public void DuringNextCleanCopy(Func<Task> probe) => _duringNextCleanCopy = probe;

    public async Task<byte[]?> GetCleanCopyAsync(string protocol, CancellationToken ct)
    {
        Interlocked.Increment(ref _cleanCopyCount);
        if (Interlocked.Exchange(ref _duringNextCleanCopy, null) is { } probe)
        {
            await probe();
        }

        return HasDocument(protocol) ? CleanPdf : null;
    }

    /// <summary>O catálogo 0.1.0, o das leituras de IngestionQueryFactory.</summary>
    public static readonly IngestionCatalog DefaultCatalog = new("0.1.0",
        new Dictionary<string, string> { ["hematologia"] = "Hematologia", ["bioquimica"] = "Bioquímica" },
        [
            new CatalogExam("hemoglobina", "Hemoglobina", "hematologia", "g/dL", 1),
            new CatalogExam("glicose_jejum", "Glicose de jejum", "bioquimica", "mg/dL", 0),
            new CatalogExam("tgo", "TGO (AST)", "bioquimica", "U/L", 0),
        ]);

    /// <summary>O catálogo que o motor publica agora. Quem troca devolve o <see cref="DefaultCatalog"/> no fim.</summary>
    public IngestionCatalog Catalog { get; set; } = DefaultCatalog;

    public Task<IngestionCatalog> GetCatalogAsync(CancellationToken ct) => Task.FromResult(Catalog);

    private bool HasDocument(string protocol) =>
        _last.TryGetValue(protocol, out var q) && IngestionStates.ComDocumento.Contains(q.Estado);
}

/// <summary>Servidor HTTP falso para o cliente: responde pelo roteiro e guarda o que recebeu.</summary>
public sealed class StubHttpHandler(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
{
    private readonly ConcurrentQueue<RecordedRequest> _requests = new();

    public IReadOnlyCollection<RecordedRequest> Requests => _requests.ToArray();

    public HttpClient Client(string code)
    {
        var client = new HttpClient(this) { BaseAddress = new Uri("http://modulo.invalid/") };
        client.DefaultRequestHeaders.Authorization = new("Bearer", code);
        return client;
    }

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
    {
        long? length = null;
        if (request.Content is not null)
        {
            length = (await request.Content.ReadAsByteArrayAsync(cancellationToken)).Length;
        }

        _requests.Enqueue(new RecordedRequest(
            $"{request.Method} {request.RequestUri!.AbsolutePath}",
            request.Headers.Authorization?.ToString(),
            request.Headers.TryGetValues("Conta", out var conta) ? conta.Single() : null,
            length,
            request.Content?.Headers.ContentType?.MediaType));
        return respond(request);
    }
}

public sealed record RecordedRequest(string Line, string? Authorization, string? Conta, long? ContentLength, string? ContentType);

/// <summary>Teste contra o simulador do João: ignorado se INGESTAO_URL, INGESTAO_CODIGO ou INGESTAO_LAUDO faltam.</summary>
public sealed class SimuladorFactAttribute : FactAttribute
{
    private static readonly string[] Variables = ["INGESTAO_URL", "INGESTAO_CODIGO", "INGESTAO_LAUDO"];

    public SimuladorFactAttribute()
    {
        if (Variables.Any(v => string.IsNullOrEmpty(Environment.GetEnvironmentVariable(v))))
        {
            Skip = "simulador do motor não configurado (INGESTAO_URL, INGESTAO_CODIGO, INGESTAO_LAUDO)";
        }
    }
}
