using System.Net;
using System.Text;
using Sanduleak.Core.Modules.Ingestion;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.TestKit;

namespace Sanduleak.UnitTests.Ingestion;

public sealed class IngestionClientTests
{
    private static string Fixture(string name) => File.ReadAllText(RepoPaths.File("tests", "Sanduleak.TestKit", "Fixtures", "contrato", name));

    [Fact]
    public void Given_example_consulta_lendo_When_parsing_and_validating_Then_valid_with_expected_items()
    {
        var query = IngestionJson.ParseQuery(Fixture("consulta_lendo.json"));

        Assert.True(IngestionQueryValidator.IsValid(query));
        Assert.Equal("lendo", query.Estado);
        var first = query.Paginas![0].Itens[0];
        Assert.Equal("hemoglobina", first.ExameId);
        Assert.Equal(13.2m, first.ValorPadrao);
        Assert.Equal("11,5 a 15,5", first.Impresso.Referencia);
        Assert.Equal("nome_nao_reconhecido", Assert.Single(query.Paginas[0].Itens[1].Motivos));
    }

    [Fact]
    public void Given_item_aceitar_without_valor_padrao_When_validating_Then_invalid()
    {
        var query = IngestionQueryFactory.Pronto("p", IngestionQueryFactory.Aceitar(1, "hemoglobina", 13.2m) with { ValorPadrao = null });

        Assert.False(IngestionQueryValidator.IsValid(query));
    }

    [Fact]
    public void Given_item_confirmar_without_motivos_When_validating_Then_invalid()
    {
        var query = IngestionQueryFactory.Pronto("p", IngestionQueryFactory.Confirmar(1, "TGO", "nome_nao_reconhecido") with { Motivos = [] });

        Assert.False(IngestionQueryValidator.IsValid(query));
    }

    [Fact]
    public void Given_items_in_page_aguardando_When_validating_Then_invalid()
    {
        var pronto = IngestionQueryFactory.Pronto("p", IngestionQueryFactory.Aceitar(1, "hemoglobina", 13.2m));
        var query = pronto with { Estado = "lendo", Paginas = [pronto.Paginas![0] with { Estado = "aguardando" }] };

        Assert.False(IngestionQueryValidator.IsValid(query));
    }

    [Fact]
    public void Given_response_with_unknown_fields_When_parsing_Then_ignored()
    {
        var json = Fixture("consulta_recusada.json").Replace("\"estado\"", "\"campo_novo\": {\"x\": 1}, \"estado\"", StringComparison.Ordinal);

        var query = IngestionJson.ParseQuery(json);

        Assert.Equal("recusado", query.Estado);
        Assert.Equal("tempo_esgotado", query.Recusa);
        Assert.True(IngestionQueryValidator.IsValid(query));
    }

    [Fact]
    public async Task Given_server_returns_202_When_sending_Then_Accepted_and_request_has_Bearer_Conta_and_ContentLength()
    {
        // Given
        var stub = new StubHttpHandler(_ => Json(HttpStatusCode.Accepted, """{"protocolo":"0f3c9a52-7b1e-4c1d-9a55-2f6d1c0e8b11"}"""));
        var client = new IngestionClient(stub.Client("codigo-de-teste-com-32-caracteres-xx"));
        var pdf = PdfFactory.Fictitious();

        // When
        var outcome = await client.SendAsync(new MemoryStream(pdf), pdf.Length, "abc123", CancellationToken.None);

        // Then
        var accepted = Assert.IsType<SendOutcome.Accepted>(outcome);
        Assert.Equal("0f3c9a52-7b1e-4c1d-9a55-2f6d1c0e8b11", accepted.Protocol);
        var request = Assert.Single(stub.Requests);
        Assert.Equal("POST /leituras", request.Line);
        Assert.Equal("Bearer codigo-de-teste-com-32-caracteres-xx", request.Authorization);
        Assert.Equal("abc123", request.Conta);
        Assert.Equal(pdf.Length, request.ContentLength);
        Assert.Equal("application/pdf", request.ContentType);
    }

    [Fact]
    public async Task Given_server_returns_503_When_sending_Then_Busy()
    {
        var stub = new StubHttpHandler(_ => Json(HttpStatusCode.ServiceUnavailable, """{"erro":"ocupado"}"""));
        var client = new IngestionClient(stub.Client("codigo-de-teste-com-32-caracteres-xx"));

        var outcome = await client.SendAsync(new MemoryStream(PdfFactory.Fictitious()), 82, "abc123", CancellationToken.None);

        Assert.IsType<SendOutcome.Busy>(outcome);
    }

    [Fact]
    public async Task Given_server_returns_404_When_querying_Then_null()
    {
        var stub = new StubHttpHandler(_ => Json(HttpStatusCode.NotFound, """{"erro":"protocolo_desconhecido"}"""));
        var client = new IngestionClient(stub.Client("codigo-de-teste-com-32-caracteres-xx"));

        Assert.Null(await client.QueryAsync("0f3c9a52-7b1e-4c1d-9a55-2f6d1c0e8b11", CancellationToken.None));
    }

    [Fact]
    public async Task Given_catalog_fixture_When_getting_catalog_Then_version_and_exams()
    {
        var stub = new StubHttpHandler(_ => Json(HttpStatusCode.OK, Fixture("catalogo.json")));
        var client = new IngestionClient(stub.Client("codigo-de-teste-com-32-caracteres-xx"));

        var catalog = await client.GetCatalogAsync(CancellationToken.None);

        Assert.Equal("0.1.0", catalog.Versao);
        Assert.Contains(catalog.Exames, e => e is { Id: "hemoglobina", UnidadePadrao: "g/dL", CasasDecimais: 1, Grupo: "hematologia" });
    }

    private static HttpResponseMessage Json(HttpStatusCode status, string body) =>
        new(status) { Content = new StringContent(body, Encoding.UTF8, "application/json") };
}

public sealed class IngestionClientOfflineTests
{
    [Fact]
    public async Task Given_module_refusing_connection_When_sending_Then_unavailable_not_exception()
    {
        // Given
        var stub = new StubHttpHandler(_ => throw new HttpRequestException("conexão recusada"));
        var client = new IngestionClient(stub.Client("codigo"));

        // When
        var outcome = await client.SendAsync(new MemoryStream([1, 2, 3]), 3, new string('a', 32), CancellationToken.None);

        // Then
        Assert.IsType<SendOutcome.Unavailable>(outcome);
    }

    [Fact]
    public async Task Given_module_timing_out_When_sending_Then_unavailable_not_exception()
    {
        // Given
        var stub = new StubHttpHandler(_ => throw new TaskCanceledException("prazo do HttpClient"));
        var client = new IngestionClient(stub.Client("codigo"));

        // When
        var outcome = await client.SendAsync(new MemoryStream([1, 2, 3]), 3, new string('a', 32), CancellationToken.None);

        // Then
        Assert.IsType<SendOutcome.Unavailable>(outcome);
    }
}
