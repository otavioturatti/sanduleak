using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Access;

[Collection(ApiCompartilhada.Name)]
public sealed class LinkDeVisitaTests(SanduleakApiFactory api)
{
    private static async Task<string> CreateLinkAsync(TestChild child)
    {
        var response = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/visit-links", null);
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        var link = (await response.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("link").GetString()!;
        return link[(link.IndexOf("#v=", StringComparison.Ordinal) + 3)..];
    }

    private async Task<(HttpClient Client, HttpResponseMessage Response)> OpenAsync(string token, string device)
    {
        var client = api.CreateApiClient();
        return (client, await client.PostAsJsonAsync($"/api/v1/visit-links/{token}/open", new { deviceId = device }));
    }

    private async Task<long> NoticesAsync(TestChild child)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(
            "select count(*) from notify.outbox where user_id = @u and template = 'uso_do_link_de_visita'", conn);
        cmd.Parameters.AddWithValue("u", child.Guardian.Id.Value);
        return (long)(await cmd.ExecuteScalarAsync())!;
    }

    [Fact]
    public async Task Given_visit_link_When_opened_Then_visitor_reads_exams_and_cannot_grant()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var token = await CreateLinkAsync(child);

        // When
        var (visitor, response) = await OpenAsync(token, "aparelho-pronto-socorro");

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        Assert.Equal(HttpStatusCode.OK, (await visitor.GetAsync($"/api/v1/children/{child.Id}/exams")).StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await visitor.GetAsync($"/api/v1/children/{child.Id}/grants")).StatusCode);
        var mine = await visitor.GetFromJsonAsync<JsonElement>("/api/v1/me/children");
        Assert.Equal("visitante", Assert.Single(mine.GetProperty("items").EnumerateArray()).GetProperty("perfil").GetString());
    }

    [Fact]
    public async Task Given_link_opened_When_second_device_opens_Then_404_and_single_family_notice()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var token = await CreateLinkAsync(child);
        await OpenAsync(token, "aparelho-1");

        // When
        var (_, second) = await OpenAsync(token, "aparelho-2");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, second.StatusCode);
        Assert.False(second.Headers.Contains("Set-Cookie"));
        Assert.Equal(1, await NoticesAsync(child));
    }

    [Fact]
    public async Task Given_link_cancelled_When_visitor_calls_Then_404()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var token = await CreateLinkAsync(child);
        var (visitor, _) = await OpenAsync(token, "aparelho-1");

        // When
        var cancel = await child.Guardian.Client.DeleteAsync($"/api/v1/children/{child.Id}/visit-links");

        // Then
        Assert.Equal(HttpStatusCode.NoContent, cancel.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, (await visitor.GetAsync($"/api/v1/children/{child.Id}/exams")).StatusCode);
    }

    [Fact]
    public async Task Given_link_cancelled_before_opening_When_opening_Then_404()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var token = await CreateLinkAsync(child);
        await child.Guardian.Client.DeleteAsync($"/api/v1/children/{child.Id}/visit-links");

        // When
        var (_, response) = await OpenAsync(token, "aparelho-1");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Given_24_hours_passed_When_visitor_calls_Then_404()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var token = await CreateLinkAsync(child);
        var (visitor, _) = await OpenAsync(token, "aparelho-1");

        // When
        api.Clock.Advance(TimeSpan.FromHours(24) + TimeSpan.FromMinutes(1));

        // Then
        Assert.Equal(HttpStatusCode.NotFound, (await visitor.GetAsync($"/api/v1/children/{child.Id}/exams")).StatusCode);
    }
}
