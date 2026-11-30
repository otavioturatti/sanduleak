using System.Net;
using System.Net.Http.Json;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Documents;

/// <summary>
/// GET /documents/{documentId}/pages/{n}: além de quem enviou e de quem a família liberou, o profissional nível
/// tudo vê a página de qualquer laudo da família (CopiaLimpa "próprio ou liberado" conta o laudo da família como
/// liberado, pedido de 28/11/2026), e quem está habilitado a confirmar aquele documento (mesma condição de
/// DecidirLeitura.CanConfirm) também vê. Isso não relaxa a regra geral de CopiaLimpa para o nível essencial.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class PaginaDoDocumentoTests(SanduleakApiFactory api)
{
    private static Task<HttpResponseMessage> PageAsync(HttpClient client, Guid doc, int n = 1) =>
        client.GetAsync($"/api/v1/documents/{doc}/pages/{n}");

    [Fact]
    public async Task Given_professional_tudo_before_validating_family_document_When_getting_page_Then_200()
    {
        // Given (o laudo da família conta como liberado para quem tem nível tudo, mesmo sem validar ainda)
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, professional.Id, "tudo");

        // When
        var response = await PageAsync(professional.Client, doc.Id);

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }

    [Fact]
    public async Task Given_professional_essencial_on_family_document_not_sent_by_them_When_getting_page_Then_404()
    {
        // Given (nível essencial não ganha o laudo da família como liberado: a regra geral de CopiaLimpa continua)
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, professional.Id, "essencial");

        // When
        var response = await PageAsync(professional.Client, doc.Id);

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Given_professional_who_validated_family_document_When_getting_page_Then_200()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, professional.Id, "tudo");
        Assert.Equal(HttpStatusCode.NoContent,
            (await professional.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/validate", new { })).StatusCode);

        // When
        var response = await PageAsync(professional.Client, doc.Id);

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }

    [Fact]
    public async Task Given_uploader_When_getting_own_page_Then_200()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();

        // When
        var response = await PageAsync(doc.Child.Guardian.Client, doc.Id);

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }
}
