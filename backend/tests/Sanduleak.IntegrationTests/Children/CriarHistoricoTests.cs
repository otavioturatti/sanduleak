using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.Core.Modules.Review;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Children;

[Collection(ApiCompartilhada.Name)]
public sealed class CriarHistoricoTests(SanduleakApiFactory api)
{
    [Fact]
    public async Task Given_responsavel_When_creating_child_with_two_proofs_Then_201_listed_with_bond_pendente_and_review_item_pending()
    {
        // Given
        var guardian = await UserFactory.Responsavel(api);

        // When
        var response = await guardian.Client.PostAsync("/api/v1/children", ChildFactory.Form("Criança Fictícia", "2020-03-14"));

        // Then
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        var created = await response.Content.ReadFromJsonAsync<JsonElement>();
        var childId = created.GetProperty("childId").GetGuid();
        Assert.Equal("pendente", created.GetProperty("vinculo").GetString());

        var item = Assert.Single(await MyChildrenAsync(guardian), c => c.GetProperty("childId").GetGuid() == childId);
        Assert.Equal("pendente", item.GetProperty("vinculo").GetString());
        Assert.Equal(JsonValueKind.Null, item.GetProperty("perfil").ValueKind);
        Assert.Equal(("pendente", 2), await ReviewItemAsync(childId));
    }

    [Fact]
    public async Task Given_proof_that_is_not_pdf_jpeg_or_png_When_creating_Then_400_and_nothing_stored()
    {
        // Given
        var guardian = await UserFactory.Responsavel(api);
        var form = ChildFactory.Form("Criança Fictícia", "2020-03-14", certidao: "GIF89a não é aceito"u8.ToArray());

        // When
        var response = await guardian.Client.PostAsync("/api/v1/children", form);

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Empty(await MyChildrenAsync(guardian));
    }

    [Fact]
    public async Task Given_other_user_When_listing_me_children_Then_does_not_see_the_child()
    {
        // Given
        var guardian = await UserFactory.Responsavel(api);
        await guardian.Client.PostAsync("/api/v1/children", ChildFactory.Form("Criança Fictícia", "2020-03-14"));
        var other = await UserFactory.Responsavel(api);

        // When
        var children = await MyChildrenAsync(other);

        // Then
        Assert.Empty(children);
    }

    [Fact]
    public async Task Given_bond_approved_by_command_When_listing_me_children_Then_profile_responsavel_and_bond_approved()
    {
        // Given
        var guardian = await UserFactory.Responsavel(api);
        var created = await (await guardian.Client.PostAsync("/api/v1/children", ChildFactory.Form("Criança Fictícia", "2020-03-14")))
            .Content.ReadFromJsonAsync<JsonElement>();
        var childId = new ChildId(created.GetProperty("childId").GetGuid());

        // When
        await BondApproval.ApproveAsync(api.Database.ReviewConnection, childId, "conferência local de teste", CancellationToken.None);

        // Then
        var item = Assert.Single(await MyChildrenAsync(guardian));
        Assert.Equal("aprovado", item.GetProperty("vinculo").GetString());
        Assert.Equal("responsavel", item.GetProperty("perfil").GetString());
    }

    private static async Task<List<JsonElement>> MyChildrenAsync(TestUser user)
    {
        var body = await user.Client.GetFromJsonAsync<JsonElement>("/api/v1/me/children");
        return [.. body.GetProperty("items").EnumerateArray()];
    }

    private async Task<(string Status, int Evidences)> ReviewItemAsync(Guid childId)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(
            "select status, cardinality(evidence_keys) from review.queue where child_id = @c and kind = 'vinculo'", conn);
        cmd.Parameters.AddWithValue("c", childId);
        await using var reader = await cmd.ExecuteReaderAsync();
        Assert.True(await reader.ReadAsync());
        return (reader.GetString(0), reader.GetInt32(1));
    }
}
