using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Documents;

/// <summary>
/// POST /documents/{documentId}/discard: nunca DELETE físico, só o novo estado terminal "descartado", restrito a
/// quem enviou ou à família, e nunca a partir de "conferido".
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class DescartarDocumentoTests(SanduleakApiFactory api)
{
    [Fact]
    public async Task Given_pending_document_sent_by_family_When_discarding_Then_204_and_status_descartado()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();

        // When
        var response = await doc.Child.Guardian.Client.PostAsync($"/api/v1/documents/{doc.Id}/discard", null);

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        Assert.Equal("descartado", (await api.DocumentRowAsync(doc.Id)).Status);
    }

    [Fact]
    public async Task Given_document_already_confirmed_When_discarding_Then_409_and_status_unchanged()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        // When
        var response = await doc.Child.Guardian.Client.PostAsync($"/api/v1/documents/{doc.Id}/discard", null);

        // Then (o mesmo código da confirmação de página, não um código novo)
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        var problem = await response.Content.ReadFromJsonAsync<JsonElement>();
        Assert.EndsWith("pagina_ja_confirmada", problem.GetProperty("type").GetString());
        Assert.Equal("conferido", (await api.DocumentRowAsync(doc.Id)).Status);
    }

    [Fact]
    public async Task Given_document_with_manual_entry_When_discarding_Then_409()
    {
        // Given (sem leitura automática, registrado à mão: também não pode ser descartado)
        var doc = await api.SendDocumentAsync(p => Q.ProntoPages(p, [null]));
        await api.PollAsync();
        await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/manual", new { data = "2026-03-14", tipo = "Receita" });

        // When
        var response = await doc.Child.Guardian.Client.PostAsync($"/api/v1/documents/{doc.Id}/discard", null);

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
    }

    [Fact]
    public async Task Given_discarded_document_When_getting_it_Then_404_as_if_it_did_not_exist()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        await doc.Child.Guardian.Client.PostAsync($"/api/v1/documents/{doc.Id}/discard", null);

        // When
        var document = await doc.Child.Guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}");
        var readings = await doc.Child.Guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}/readings");
        var page = await doc.Child.Guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}/pages/1");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, document.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, readings.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, page.StatusCode);
    }

    [Fact]
    public async Task Given_professional_who_did_not_send_When_discarding_Then_404()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var stranger = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, stranger.Id, "tudo");

        // When
        var response = await stranger.Client.PostAsync($"/api/v1/documents/{doc.Id}/discard", null);

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.NotEqual("descartado", (await api.DocumentRowAsync(doc.Id)).Status);
    }

    [Fact]
    public async Task Given_document_sent_by_professional_When_family_discards_by_mistake_Then_204()
    {
        // Given: documento associado à criança errada por engano; a família pode descartar mesmo não tendo enviado.
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(child.Id, professional.Id, "tudo");
        var doc = await api.SendDocumentAsync(child, professional, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();

        // When
        var response = await child.Guardian.Client.PostAsync($"/api/v1/documents/{doc.Id}/discard", null);

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        Assert.Equal("descartado", (await api.DocumentRowAsync(doc.Id)).Status);
    }

    [Fact]
    public async Task Given_discarded_document_When_confirming_page_Then_404()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        await doc.Child.Guardian.Client.PostAsync($"/api/v1/documents/{doc.Id}/discard", null);

        // When
        var response = await doc.Child.Guardian.Client.PostAsJsonAsync(
            $"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }
}
