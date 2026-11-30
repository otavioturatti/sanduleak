using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Children;

/// <summary>GET /me/children devolve a data de nascimento (children.children.birth_date, que faltava no SELECT).</summary>
[Collection(ApiCompartilhada.Name)]
public sealed class MinhasCriancasTests(SanduleakApiFactory api)
{
    [Fact]
    public async Task Given_child_with_guardian_When_listing_my_children_Then_birth_date_comes_back()
    {
        // Given
        var guardian = await UserFactory.Responsavel(api);
        var response = await guardian.Client.PostAsync("/api/v1/children", ChildFactory.Form("Criança Fictícia", "2020-03-14"));
        var created = await response.Content.ReadFromJsonAsync<JsonElement>();
        var childId = created.GetProperty("childId").GetGuid();

        // When
        var body = await guardian.Client.GetFromJsonAsync<JsonElement>("/api/v1/me/children");

        // Then
        var item = Assert.Single(body.GetProperty("items").EnumerateArray(), c => c.GetProperty("childId").GetGuid() == childId);
        Assert.Equal("2020-03-14", item.GetProperty("dataNascimento").GetString());
    }
}
