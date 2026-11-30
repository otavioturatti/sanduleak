using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Timeline;

/// <summary>
/// Item "documento que se explica" (origem, laboratório, coleta e posso_conferir) e laudo recusado visível só para
/// quem o enviou.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class LinhaDoTempoDetalhesTests(SanduleakApiFactory api)
{
    private static async Task<JsonElement> ItemAsync(TestChild child)
    {
        var body = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/timeline");
        return Assert.Single(body.GetProperty("items").EnumerateArray());
    }

    [Fact]
    public async Task Given_pending_document_from_family_When_getting_timeline_Then_origem_familia()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));

        // When
        var item = await ItemAsync(doc.Child);

        // Then (ainda não há leitura pronta: não houve poll; mesmo assim a origem já é conhecida)
        Assert.Equal("familia", item.GetProperty("origem").GetString());
    }

    [Fact]
    public async Task Given_conferred_document_When_getting_timeline_Then_lab_date_and_posso_conferir_true_for_author()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        // When
        var item = await ItemAsync(doc.Child);

        // Then
        Assert.Equal("familia", item.GetProperty("origem").GetString());
        Assert.Equal("Laboratório Aurora", item.GetProperty("laboratorio").GetString());
        Assert.True(item.GetProperty("podeConferir").GetBoolean());
    }

    [Fact]
    public async Task Given_rejected_document_When_author_gets_timeline_Then_shown_as_recusado()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Recusado(p, "senha_de_abertura"));
        await api.PollAsync();

        // When
        var item = await ItemAsync(doc.Child);

        // Then
        Assert.Equal(("documento", "recusado"), (item.GetProperty("tipo").GetString(), item.GetProperty("status").GetString()));
        Assert.Equal("senha_de_abertura", item.GetProperty("recusa").GetString());
    }

    [Fact]
    public async Task Given_rejected_document_from_other_professional_When_guardian_with_full_access_gets_timeline_Then_never_shown()
    {
        // Given: a família tem permissão "Sim" na linha do tempo, mas o laudo recusado é de outro profissional
        var family = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(family.Child.Id, professional.Id, "tudo");
        var rejected = await api.SendDocumentAsync(family.Child, professional, p => Q.Recusado(p, "senha_de_abertura"));
        await api.PollAsync();

        // When
        var body = await family.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{family.Child.Id}/timeline");

        // Then: só o documento da família aparece; o recusado do profissional nunca aparece para ela
        var items = body.GetProperty("items").EnumerateArray().ToList();
        Assert.DoesNotContain(items, i => i.GetProperty("documentId").GetGuid() == rejected.Id);
        Assert.Contains(items, i => i.GetProperty("documentId").GetGuid() == family.Id);
    }
}
