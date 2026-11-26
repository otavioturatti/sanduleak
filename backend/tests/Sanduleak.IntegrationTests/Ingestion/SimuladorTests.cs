using Sanduleak.Core.Modules.Ingestion;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Ingestion;

/// <summary>
/// Contra o simulador do João de pé (python -m ia.simulador). Roda só com INGESTAO_URL, INGESTAO_CODIGO e
/// INGESTAO_LAUDO (um PDF de ia/simulador/acervo/para-enviar/) definidos; sem eles, aparece como ignorado.
/// </summary>
public sealed class SimuladorTests
{
    [SimuladorFact]
    [Trait("Category", "Simulador")]
    public async Task Given_simulator_up_When_sending_fictitious_laudo_Then_reaches_pronto_with_valid_responses()
    {
        // Given
        using var http = new HttpClient { BaseAddress = new Uri(Environment.GetEnvironmentVariable("INGESTAO_URL")!), Timeout = TimeSpan.FromMinutes(3) };
        http.DefaultRequestHeaders.Authorization = new("Bearer", Environment.GetEnvironmentVariable("INGESTAO_CODIGO"));
        var client = new IngestionClient(http);
        var pdf = await File.ReadAllBytesAsync(Environment.GetEnvironmentVariable("INGESTAO_LAUDO")!);

        // When
        var sent = Assert.IsType<SendOutcome.Accepted>(
            await client.SendAsync(new MemoryStream(pdf), pdf.Length, "conta-teste-backend", CancellationToken.None));
        IngestionQuery? query = null;
        for (var i = 0; i < 300 && query?.Estado is not ("pronto" or "recusado"); i++)
        {
            await Task.Delay(TimeSpan.FromSeconds(1));
            query = await client.QueryAsync(sent.Protocol, CancellationToken.None);
            Assert.NotNull(query);
            Assert.True(IngestionQueryValidator.IsValid(query));
        }

        // Then
        Assert.Equal("pronto", query!.Estado);
        Assert.NotNull(await client.GetPageImageAsync(sent.Protocol, 1, CancellationToken.None));
        Assert.NotNull(await client.GetCleanCopyAsync(sent.Protocol, CancellationToken.None));
    }
}
