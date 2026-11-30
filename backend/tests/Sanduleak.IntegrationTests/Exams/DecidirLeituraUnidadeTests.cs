using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Exams;

/// <summary>
/// A decisão "corrigido" exige a unidade do valor digitado, conferida contra a unidade padrão do exame
/// (catálogo). A API nunca converte sozinha, por não ter uma fonte confiável de fator de conversão.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class DecidirLeituraUnidadeTests(SanduleakApiFactory api)
{
    private async Task<(SentDocument Doc, Guid ReadingId)> ReadingAsync()
    {
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Confirmar(1, "TGO", "fora_da_faixa_plausivel", "tgo", 31m)));
        await api.PollAsync();
        var readings = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}/readings");
        var reading = readings.GetProperty("paginas")[0].GetProperty("itens")[0].GetProperty("readingId").GetGuid();
        return (doc, reading);
    }

    [Fact]
    public async Task Given_corrected_value_without_unit_When_deciding_Then_400()
    {
        // Given
        var (doc, reading) = await ReadingAsync();

        // When
        var response = await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/readings/{reading}/decision",
            new { decisao = "corrigido", valorCorrigido = 33m });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Given_corrected_value_with_wrong_unit_When_deciding_Then_400_and_never_converts()
    {
        // Given (o exame "tgo" é U/L no catálogo fictício; mg/dL é outra grandeza)
        var (doc, reading) = await ReadingAsync();

        // When
        var response = await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/readings/{reading}/decision",
            new { decisao = "corrigido", valorCorrigido = 33m, unidadeCorrigida = "mg/dL" });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Given_corrected_value_with_standard_unit_When_deciding_Then_204()
    {
        // Given
        var (doc, reading) = await ReadingAsync();

        // When
        var response = await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/readings/{reading}/decision",
            new { decisao = "corrigido", valorCorrigido = 33m, unidadeCorrigida = "U/L" });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
    }

    [Fact]
    public async Task Given_api_cache_with_older_catalog_When_deciding_Then_requires_the_unit_the_readings_route_shows()
    {
        // Given: a API guarda o catálogo 0.1.0 em memória (TGO em U/L). O motor passa a publicar o 0.2.0, que corrige
        // a unidade padrão do TGO para UI/L, e lê este laudo já com ele. A decisão acontece sem passar por GET
        // /readings antes (o id sai do banco, por fora, como em ConfirmarPaginaTests), para o cache continuar como
        // a API o guardou: só assim a divergência entre a decisão e a rota de leituras aparece.
        // Avança o relógio para o cache de catálogo (que pode ter sobrado de outro teste da mesma coleção) vencer e
        // esta busca forçar um pedido de verdade ao catálogo atual, ainda o 0.1.0.
        api.Clock.Advance(TimeSpan.FromHours(1));
        var child = await Sanduleak.TestKit.ChildFactory.WithGuardian(api, await Sanduleak.TestKit.UserFactory.Responsavel(api));
        await child.Guardian.Client.GetAsync($"/api/v1/children/{child.Id}/exams");

        api.Ingestion.Catalog = FakeIngestion.DefaultCatalog with
        {
            Exames = [.. FakeIngestion.DefaultCatalog.Exames.Where(e => e.Id != "tgo"), new("tgo", "TGO (AST)", "bioquimica", "UI/L", 0)],
            Versao = "0.2.0",
        };
        try
        {
            var versions = new Dictionary<string, string>(Q.VersoesLeitura) { ["catalogo"] = "0.2.0" };
            var doc = await api.SendDocumentAsync(child, child.Guardian,
                p => Q.Pronto(p, Q.Confirmar(1, "TGO", "fora_da_faixa_plausivel", "tgo", 31m)) with { Versoes = versions });
            await api.PollAsync();
            var reading = await ReadingIdAsync(doc.Id);

            // When: decide com a unidade antiga, ainda em memória na API.
            var comUnidadeAntiga = await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/readings/{reading}/decision",
                new { decisao = "corrigido", valorCorrigido = 33m, unidadeCorrigida = "U/L" });

            // Then: recusa (a unidade do catálogo deste documento, 0.2.0, é UI/L, não U/L).
            Assert.Equal(HttpStatusCode.BadRequest, comUnidadeAntiga.StatusCode);

            // E a mesma unidade que a rota de leituras mostra é aceita.
            var leituras = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}/readings");
            var mostrada = leituras.GetProperty("paginas")[0].GetProperty("itens")[0].GetProperty("unidadePadrao").GetString();
            var comUnidadeAtual = await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/readings/{reading}/decision",
                new { decisao = "corrigido", valorCorrigido = 33m, unidadeCorrigida = mostrada });
            Assert.Equal(("UI/L", HttpStatusCode.NoContent), (mostrada, comUnidadeAtual.StatusCode));
        }
        finally
        {
            api.Ingestion.Catalog = FakeIngestion.DefaultCatalog;
        }
    }

    private async Task<Guid> ReadingIdAsync(Guid document)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select id from exams.readings where document_id = @d", conn);
        cmd.Parameters.AddWithValue("d", document);
        return (Guid)(await cmd.ExecuteScalarAsync())!;
    }
}
