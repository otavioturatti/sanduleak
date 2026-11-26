using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Access;

[Collection(ApiCompartilhada.Name)]
public sealed class ConcessoesTests(SanduleakApiFactory api)
{
    private static async Task<string> PersonalCodeAsync(TestUser user) =>
        (await user.Client.GetFromJsonAsync<JsonElement>("/api/v1/me/personal-code")).GetProperty("codigo").GetString()!;

    private static Task<HttpResponseMessage> GrantAsync(TestChild child, string code, string? nivel = "tudo", bool ateRevogar = false) =>
        child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/grants", new { codigoPessoal = code, nivel, ateRevogar });

    private static async Task<JsonElement> MyChildAsync(TestUser user, TestChild child)
    {
        var body = await user.Client.GetFromJsonAsync<JsonElement>("/api/v1/me/children");
        return body.GetProperty("items").EnumerateArray().Single(i => i.GetProperty("childId").GetGuid() == child.Id.Value);
    }

    [Fact]
    public async Task Given_two_grant_clicks_at_once_When_revoking_the_one_created_Then_professional_loses_access()
    {
        // Given (revisão final, Important 2: dois cliques não deixam concessão ativa sobrando)
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        var code = await PersonalCodeAsync(professional);
        var responses = await Task.WhenAll(GrantAsync(child, code), GrantAsync(child, code));

        // When
        var created = responses.Single(r => r.StatusCode == HttpStatusCode.Created);
        var grant = (await created.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("grantId").GetGuid();
        await child.Guardian.Client.DeleteAsync($"/api/v1/children/{child.Id}/grants/{grant}");

        // Then
        Assert.Contains(responses, r => r.StatusCode == HttpStatusCode.Conflict);
        Assert.Equal(HttpStatusCode.NotFound, (await professional.Client.GetAsync($"/api/v1/children/{child.Id}/about")).StatusCode);
    }

    [Fact]
    public async Task Given_expired_grant_When_granting_again_Then_201()
    {
        // Given (concessão vencida pela data não impede conceder de novo)
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(child.Id, professional.Id, "tudo", expiresAt: api.Clock.GetUtcNow().AddDays(-1));

        // When
        var response = await GrantAsync(child, await PersonalCodeAsync(professional));

        // Then
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
    }

    [Fact]
    public async Task Given_professional_When_getting_personal_code_Then_8_chars_without_ambiguous_letters()
    {
        // Given
        var professional = await UserFactory.Profissional(api);

        // When
        var code = await PersonalCodeAsync(professional);

        // Then
        Assert.Matches("^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{8}$", code);
    }

    [Fact]
    public async Task Given_responsavel_When_getting_personal_code_Then_404()
    {
        // Given
        var guardian = await UserFactory.Responsavel(api);

        // When
        var response = await guardian.Client.GetAsync("/api/v1/me/personal-code");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Given_guardian_with_approved_bond_When_granting_by_personal_code_Then_professional_sees_child_with_level()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);

        // When
        var response = await GrantAsync(child, await PersonalCodeAsync(professional), "essencial");

        // Then
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        var seen = await MyChildAsync(professional, child);
        Assert.Equal("profissional_essencial", seen.GetProperty("perfil").GetString());
    }

    [Fact]
    public async Task Given_bond_pending_When_granting_Then_404_and_no_grant()
    {
        // Given: sem vínculo aprovado o histórico ainda não vale (decisão do Plano 1).
        var guardian = await UserFactory.Responsavel(api);
        var child = await ChildFactory.Pending(api, guardian);
        var professional = await UserFactory.Profissional(api);

        // When
        var response = await GrantAsync(child, await PersonalCodeAsync(professional));

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        var list = await professional.Client.GetFromJsonAsync<JsonElement>("/api/v1/me/children");
        Assert.Empty(list.GetProperty("items").EnumerateArray());
    }

    [Fact]
    public async Task Given_grant_revoked_When_professional_calls_next_time_Then_404_but_still_sees_own_document()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        var created = await (await GrantAsync(child, await PersonalCodeAsync(professional))).Content.ReadFromJsonAsync<JsonElement>();
        var doc = await api.SendDocumentAsync(child, professional, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();

        // When
        var revoke = await child.Guardian.Client.DeleteAsync($"/api/v1/children/{child.Id}/grants/{created.GetProperty("grantId").GetGuid()}");

        // Then
        Assert.Equal(HttpStatusCode.NoContent, revoke.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await professional.Client.GetAsync($"/api/v1/children/{child.Id}/exams")).StatusCode);
        Assert.Equal(HttpStatusCode.OK, (await professional.Client.GetAsync($"/api/v1/documents/{doc.Id}/pages/1")).StatusCode);
    }

    [Fact]
    public async Task Given_guardian_When_changing_level_Then_professional_profile_follows()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        var created = await (await GrantAsync(child, await PersonalCodeAsync(professional))).Content.ReadFromJsonAsync<JsonElement>();

        // When
        var patch = await child.Guardian.Client.PatchAsJsonAsync(
            $"/api/v1/children/{child.Id}/grants/{created.GetProperty("grantId").GetGuid()}", new { nivel = "essencial" });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, patch.StatusCode);
        Assert.Equal("profissional_essencial", (await MyChildAsync(professional, child)).GetProperty("perfil").GetString());
    }

    [Fact]
    public async Task Given_professional_When_listing_grants_Then_404()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        await GrantAsync(child, await PersonalCodeAsync(professional));

        // When
        var response = await professional.Client.GetAsync($"/api/v1/children/{child.Id}/grants");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Given_default_grant_When_created_Then_listed_expiring_in_12_months()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var school = await UserFactory.OfKind(api, "escola");

        // When
        await GrantAsync(child, await PersonalCodeAsync(school), nivel: null);

        // Then
        var list = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/grants");
        var grant = Assert.Single(list.GetProperty("items").EnumerateArray());
        Assert.Equal("essencial", grant.GetProperty("nivel").GetString());
        Assert.Equal(api.Clock.GetUtcNow().AddMonths(12), grant.GetProperty("expiraEm").GetDateTimeOffset());
        Assert.False(grant.GetProperty("revogada").GetBoolean());
    }

    [Fact]
    public async Task Given_unknown_personal_code_When_granting_Then_404_codigo_desconhecido()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));

        // When
        var response = await GrantAsync(child, "ZZZZ2222");

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        var list = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/grants");
        Assert.Empty(list.GetProperty("items").EnumerateArray());
    }
}
