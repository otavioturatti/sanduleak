using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.School;

[Collection(ApiCompartilhada.Name)]
public sealed class VisaoDaEscolaTests(SanduleakApiFactory api)
{
    private async Task<TestUser> SchoolAsync(TestChild child)
    {
        var school = await UserFactory.OfKind(api, "escola");
        await new TestData(api.Database).GrantAsync(child.Id, school.Id, "essencial");
        return school;
    }

    private static Task<HttpResponseMessage> ObserveAsync(HttpClient client, TestChild child, string texto, string tema = "rotina") =>
        client.PostAsJsonAsync($"/api/v1/children/{child.Id}/observations", new { tema, texto });

    [Fact]
    public async Task Given_school_When_getting_school_view_Then_no_exam_values_and_only_own_observations()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var child = doc.Child;
        var guardian = child.Guardian.Client;
        await guardian.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });
        await guardian.PostAsJsonAsync($"/api/v1/children/{child.Id}/about", new { conteudo = "Gosta de música." });
        var school = await SchoolAsync(child);
        var otherSchool = await SchoolAsync(child);
        await guardian.PostAsJsonAsync($"/api/v1/children/{child.Id}/alerts", new { texto = "Sai mais cedo na sexta.", destinatarios = "todos" });
        Assert.Equal(HttpStatusCode.Created, (await ObserveAsync(school.Client, child, "Participou bem da roda.")).StatusCode);
        await ObserveAsync(otherSchool.Client, child, "Dormiu no intervalo.");

        // When
        var response = await school.Client.GetAsync($"/api/v1/children/{child.Id}/school");
        var raw = await response.Content.ReadAsStringAsync();
        var family = await guardian.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/school");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var view = JsonSerializer.Deserialize<JsonElement>(raw);
        Assert.Equal("Gosta de música.", view.GetProperty("sobre").GetProperty("conteudo").GetString());
        Assert.Equal("Sai mais cedo na sexta.", Assert.Single(view.GetProperty("alertas").EnumerateArray()).GetProperty("texto").GetString());
        var own = Assert.Single(view.GetProperty("observacoes").EnumerateArray());
        Assert.Equal(("rotina", "Participou bem da roda."), (own.GetProperty("tema").GetString(), own.GetProperty("texto").GetString()));
        Assert.DoesNotContain("13.2", raw, StringComparison.Ordinal);
        Assert.DoesNotContain("hemoglobina", raw, StringComparison.Ordinal);
        Assert.Equal(2, family.GetProperty("observacoes").GetArrayLength());
    }

    [Fact]
    public async Task Given_professional_When_posting_observation_Then_404()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(child.Id, professional.Id, "tudo");

        // When
        var post = await ObserveAsync(professional.Client, child, "Texto de teste.");
        var view = await professional.Client.GetAsync($"/api/v1/children/{child.Id}/school");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, post.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, view.StatusCode);
    }

    [Fact]
    public async Task Given_observation_over_1000_chars_or_without_theme_When_posting_Then_400()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var school = await SchoolAsync(child);

        // When
        var over = await ObserveAsync(school.Client, child, new string('a', 1001));
        var noTheme = await ObserveAsync(school.Client, child, "Texto de teste.", " ");

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, over.StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, noTheme.StatusCode);
    }
}
