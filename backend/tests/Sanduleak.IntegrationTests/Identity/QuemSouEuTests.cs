using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Identity;

[Collection(ApiCompartilhada.Name)]
public sealed class QuemSouEuTests(SanduleakApiFactory api)
{
    [Fact]
    public async Task Given_logged_in_responsavel_When_calling_me_Then_own_id_and_kind_and_unverified()
    {
        // Given
        var user = await UserFactory.Responsavel(api);

        // When
        var response = await user.Client.GetAsync("/api/v1/me");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var body = await response.Content.ReadFromJsonAsync<JsonElement>();
        Assert.Equal(user.Id.Value, body.GetProperty("userId").GetGuid());
        Assert.Equal("responsavel", body.GetProperty("tipoDeConta").GetString());
        Assert.False(body.GetProperty("verificado").GetBoolean());
    }

    [Fact]
    public async Task Given_professional_without_seal_When_calling_me_Then_kind_profissional_unverified()
    {
        // Given
        var professional = await UserFactory.Profissional(api);

        // When
        var response = await professional.Client.GetAsync("/api/v1/me");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var body = await response.Content.ReadFromJsonAsync<JsonElement>();
        Assert.Equal("profissional", body.GetProperty("tipoDeConta").GetString());
        Assert.False(body.GetProperty("verificado").GetBoolean());
    }

    [Fact]
    public async Task Given_professional_with_valid_seal_When_calling_me_Then_verificado_true()
    {
        // Given
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).ExecAsync("""
            insert into identity.verifications (id, user_id, council, number, uf, valid_until, decided_by, decided_at, basis)
            values (gen_random_uuid(), @u, 'CRM', '123456', 'MG', now() + interval '1 year', @u, now(), 'Teste.')
            """, ("u", professional.Id.Value));

        // When
        var response = await professional.Client.GetAsync("/api/v1/me");

        // Then
        var body = await response.Content.ReadFromJsonAsync<JsonElement>();
        Assert.True(body.GetProperty("verificado").GetBoolean());
    }

    [Fact]
    public async Task Given_no_session_When_calling_me_Then_401()
    {
        // Given
        var client = api.CreateApiClient();

        // When
        var response = await client.GetAsync("/api/v1/me");

        // Then
        Assert.Equal(HttpStatusCode.Unauthorized, response.StatusCode);
    }
}
