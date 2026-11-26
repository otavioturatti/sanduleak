using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Documents;

[Collection(ApiCompartilhada.Name)]
public sealed class ConsultarDocumentoTests(SanduleakApiFactory api)
{
    private async Task<SentDocument> ReadyDocumentAsync()
    {
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m), Q.Confirmar(2, "TGO", "nome_nao_reconhecido")));
        await api.PollAsync();
        return doc;
    }

    [Theory]
    [InlineData("documento")]
    [InlineData("leitura")]
    public async Task Given_other_family_When_opening_document_or_reading_by_id_Then_404_and_denial_recorded_on_owner_child(string route)
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var readings = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}/readings");
        var readingId = readings.GetProperty("paginas")[0].GetProperty("itens")[0].GetProperty("readingId").GetGuid();
        var stranger = await UserFactory.Responsavel(api);

        // When
        var response = route == "documento"
            ? await stranger.Client.GetAsync($"/api/v1/documents/{doc.Id}")
            : await stranger.Client.PostAsJsonAsync($"/api/v1/readings/{readingId}/decision", new { decisao = "nao_e_exame" });

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.Contains(await api.AuditAsync(doc.Child.Id), e => e.EndsWith(":negado", StringComparison.Ordinal));
    }

    [Fact]
    public async Task Given_document_read_When_getting_document_Then_status_pages_and_header()
    {
        var doc = await ReadyDocumentAsync();

        var body = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}");

        Assert.Equal("aguardando_conferencia", body.GetProperty("status").GetString());
        var page = Assert.Single(body.GetProperty("paginas").EnumerateArray());
        Assert.Equal(("pronta", false), (page.GetProperty("estado").GetString(), page.GetProperty("confirmada").GetBoolean()));
        Assert.Equal("Laboratório Aurora", body.GetProperty("cabecalho").GetProperty("laboratorio").GetString());
    }

    [Fact]
    public async Task Given_document_aguardando_conferencia_When_getting_readings_Then_items_with_names_from_catalog_and_nome_confere()
    {
        // Given
        var doc = await ReadyDocumentAsync();

        // When
        var body = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}/readings");

        // Then
        Assert.True(body.GetProperty("nomeConfere").GetBoolean());
        var items = body.GetProperty("paginas")[0].GetProperty("itens").EnumerateArray().ToList();
        Assert.Equal(2, items.Count);
        Assert.Equal(("hemoglobina", "Hemoglobina", "aceitar"),
            (items[0].GetProperty("exameId").GetString(), items[0].GetProperty("exameNome").GetString(), items[0].GetProperty("situacao").GetString()));
        Assert.Equal("11,5 a 15,5", items[0].GetProperty("impresso").GetProperty("referencia").GetString());
        Assert.Equal("nome_nao_reconhecido", items[1].GetProperty("motivos")[0].GetString());
    }

    [Fact]
    public async Task Given_page_available_When_getting_image_Then_png_with_no_store_and_one_audit_event()
    {
        // Given
        var doc = await ReadyDocumentAsync();

        // When
        var response = await doc.Child.Guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}/pages/1");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal("image/png", response.Content.Headers.ContentType?.MediaType);
        Assert.Contains("no-store", response.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        Assert.Equal(FakeIngestion.Png, await response.Content.ReadAsByteArrayAsync());
        Assert.Single(await api.AuditAsync(doc.Child.Id), e => e == "crianca.copia_limpa:permitido");
    }

    [Fact]
    public async Task Given_professional_essencial_who_did_not_send_When_getting_image_Then_404()
    {
        // Given
        var doc = await ReadyDocumentAsync();
        var pro = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, pro.Id, "essencial");

        // When
        var response = await pro.Client.GetAsync($"/api/v1/documents/{doc.Id}/pages/1");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Given_document_not_yet_opened_When_getting_image_Then_404()
    {
        var doc = await api.SendDocumentAsync(Q.Recebido);

        var response = await doc.Child.Guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}/pages/1");

        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Given_any_reading_response_When_serialized_Then_has_no_field_named_alterado_alto_baixo_or_recomendacao()
    {
        var doc = await ReadyDocumentAsync();

        var text = await doc.Child.Guardian.Client.GetStringAsync($"/api/v1/documents/{doc.Id}/readings");

        foreach (var forbidden in new[] { "alterado", "\"alto\"", "\"baixo\"", "recomenda", "anormal" })
        {
            Assert.DoesNotContain(forbidden, text, StringComparison.OrdinalIgnoreCase);
        }
    }
}
