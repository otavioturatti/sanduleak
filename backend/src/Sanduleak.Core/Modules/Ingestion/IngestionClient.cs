using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using System.Text.Json.Serialization;
using Sanduleak.Core.Modules.Ingestion.Contracts;

namespace Sanduleak.Core.Modules.Ingestion;

public static class IngestionJson
{
    public static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web)
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Skip,
    };

    public static IngestionQuery ParseQuery(string json) =>
        JsonSerializer.Deserialize<IngestionQuery>(json, Options) ?? throw new JsonException("consulta vazia");
}

/// <summary>
/// Cliente HTTP do módulo de ingestão (contrato, seção 8.2). O código de acesso vai no Authorization do
/// HttpClient configurado na composição, vindo de variável de ambiente.
/// </summary>
public sealed class IngestionClient(HttpClient http) : IIngestionClient
{
    private sealed record ProtocoloResposta(string Protocolo);

    private sealed record ErroResposta(string? Erro);

    private sealed record CatalogoJson(string Versao, Dictionary<string, string> Grupos, List<CatalogExam> Exames);

    public async Task<SendOutcome> SendAsync(Stream pdf, long length, string account, CancellationToken ct)
    {
        using var content = new StreamContent(pdf);
        content.Headers.ContentLength = length;
        content.Headers.ContentType = new MediaTypeHeaderValue("application/pdf");
        using var request = new HttpRequestMessage(HttpMethod.Post, "leituras") { Content = content };
        request.Headers.Add("Conta", account);
        HttpResponseMessage response;
        try
        {
            response = await http.SendAsync(request, ct);
        }
        catch (HttpRequestException)
        {
            return new SendOutcome.Unavailable();
        }
        catch (TaskCanceledException) when (!ct.IsCancellationRequested)
        {
            // Prazo do HttpClient, não o pedido cancelado por quem chamou.
            return new SendOutcome.Unavailable();
        }

        using var _ = response;
        if (response.StatusCode == HttpStatusCode.Accepted)
        {
            var body = await response.Content.ReadFromJsonAsync<ProtocoloResposta>(IngestionJson.Options, ct);
            return new SendOutcome.Accepted(body?.Protocolo ?? throw new JsonException("202 sem protocolo"));
        }

        if (response.StatusCode == HttpStatusCode.ServiceUnavailable)
        {
            return new SendOutcome.Busy();
        }

        return new SendOutcome.Failed((int)response.StatusCode, await ErrorCodeAsync(response, ct));
    }

    public async Task<IngestionQuery?> QueryAsync(string protocol, CancellationToken ct)
    {
        using var response = await http.GetAsync($"leituras/{Uri.EscapeDataString(protocol)}", ct);
        if (response.StatusCode == HttpStatusCode.NotFound)
        {
            return null;
        }

        response.EnsureSuccessStatusCode();
        return IngestionJson.ParseQuery(await response.Content.ReadAsStringAsync(ct));
    }

    public Task<byte[]?> GetPageImageAsync(string protocol, int page, CancellationToken ct) =>
        BytesAsync($"leituras/{Uri.EscapeDataString(protocol)}/paginas/{page}.png", ct);

    public Task<byte[]?> GetCleanCopyAsync(string protocol, CancellationToken ct) =>
        BytesAsync($"leituras/{Uri.EscapeDataString(protocol)}/copia-limpa.pdf", ct);

    public async Task<IngestionCatalog> GetCatalogAsync(CancellationToken ct)
    {
        var body = await http.GetFromJsonAsync<CatalogoJson>("catalogo", IngestionJson.Options, ct)
            ?? throw new JsonException("catálogo vazio");
        return new IngestionCatalog(body.Versao, body.Grupos, body.Exames);
    }

    private async Task<byte[]?> BytesAsync(string path, CancellationToken ct)
    {
        using var response = await http.GetAsync(path, ct);
        if (response.StatusCode == HttpStatusCode.NotFound)
        {
            return null;
        }

        response.EnsureSuccessStatusCode();
        return await response.Content.ReadAsByteArrayAsync(ct);
    }

    private static async Task<string?> ErrorCodeAsync(HttpResponseMessage response, CancellationToken ct)
    {
        try
        {
            return (await response.Content.ReadFromJsonAsync<ErroResposta>(IngestionJson.Options, ct))?.Erro;
        }
        catch (JsonException)
        {
            return null;
        }
    }
}

/// <summary>Catálogo em memória, renovado a cada hora ou quando uma consulta traz outra versão.</summary>
public sealed class CatalogCache(Func<IIngestionClient> client, TimeProvider clock) : ICatalogCache, IDisposable
{
    private static readonly TimeSpan Validade = TimeSpan.FromHours(1);
    private readonly SemaphoreSlim _lock = new(1, 1);
    private (IngestionCatalog Catalog, DateTimeOffset At)? _cached;

    public async Task<IngestionCatalog> GetAsync(string? expectedVersion, CancellationToken ct)
    {
        await _lock.WaitAsync(ct);
        try
        {
            var now = clock.GetUtcNow();
            if (_cached is { } c && now - c.At < Validade && (expectedVersion is null || expectedVersion == c.Catalog.Versao))
            {
                return c.Catalog;
            }

            var fresh = await client().GetCatalogAsync(ct);
            _cached = (fresh, now);
            return fresh;
        }
        finally
        {
            _lock.Release();
        }
    }

    public void Dispose() => _lock.Dispose();
}
