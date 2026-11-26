using System.Net;
using System.Net.Http.Json;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Access;

[Collection(ApiCompartilhada.Name)]
public sealed class LiberarDocumentoTests(SanduleakApiFactory api)
{
    private async Task<(SentDocument Doc, TestUser Professional)> FamilyDocumentAndProfessionalAsync()
    {
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, professional.Id, "tudo");
        return (doc, professional);
    }

    private static Task<HttpResponseMessage> ReleaseAsync(SentDocument doc, TestUser grantee, bool desfazer = false) =>
        doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/release", new { granteeId = grantee.Id.Value, desfazer });

    [Fact]
    public async Task Given_family_document_not_released_When_professional_tudo_gets_page_image_Then_404()
    {
        // Given
        var (doc, professional) = await FamilyDocumentAndProfessionalAsync();

        // When
        var response = await professional.Client.GetAsync($"/api/v1/documents/{doc.Id}/pages/1");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Given_release_to_professional_tudo_When_getting_page_image_Then_200()
    {
        // Given
        var (doc, professional) = await FamilyDocumentAndProfessionalAsync();
        Assert.Equal(HttpStatusCode.NoContent, (await ReleaseAsync(doc, professional)).StatusCode);

        // When
        var response = await professional.Client.GetAsync($"/api/v1/documents/{doc.Id}/pages/1");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }

    [Fact]
    public async Task Given_release_undone_When_getting_page_image_Then_404()
    {
        // Given
        var (doc, professional) = await FamilyDocumentAndProfessionalAsync();
        await ReleaseAsync(doc, professional);

        // When
        Assert.Equal(HttpStatusCode.NoContent, (await ReleaseAsync(doc, professional, desfazer: true)).StatusCode);

        // Then
        Assert.Equal(HttpStatusCode.NotFound, (await professional.Client.GetAsync($"/api/v1/documents/{doc.Id}/pages/1")).StatusCode);
    }

    [Fact]
    public async Task Given_release_When_done_and_undone_Then_events_in_child_chain()
    {
        // Given
        var (doc, professional) = await FamilyDocumentAndProfessionalAsync();

        // When
        await ReleaseAsync(doc, professional);
        await ReleaseAsync(doc, professional, desfazer: true);

        // Then
        var events = await api.AuditAsync(doc.Child.Id);
        Assert.Contains("documento.liberar:permitido", events);
        Assert.Contains("documento.desfazer_liberacao:permitido", events);
    }

    [Fact]
    public async Task Given_user_without_access_to_child_When_releasing_to_him_Then_404()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        var stranger = await UserFactory.Profissional(api);

        // When
        var response = await ReleaseAsync(doc, stranger);

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }
}
