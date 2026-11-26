using System.Net;
using System.Net.Http.Json;
using Npgsql;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Identity;

[Collection(ApiCompartilhada.Name)]
public sealed class LoginTests(SanduleakApiFactory api)
{
    [Fact]
    public async Task Given_new_email_When_requesting_and_confirming_link_Then_session_cookie_is_set_and_user_is_responsavel_with_account()
    {
        // Given
        var email = UserFactory.NewEmail();
        var phone = UserFactory.NewPhone();
        var client = api.CreateApiClient();

        // When
        var link = await client.PostAsJsonAsync("/api/v1/auth/link", new { email, celular = phone });
        var token = api.LastLoginToken(email);
        var confirm = await client.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = "aparelho-1" });
        var device = await client.PostAsJsonAsync("/api/v1/auth/device/confirm",
            new { token, deviceId = "aparelho-1", codigo = api.LastCode(phone) });

        // Then
        Assert.Equal(HttpStatusCode.Accepted, link.StatusCode);
        Assert.Equal(HttpStatusCode.Accepted, confirm.StatusCode);
        Assert.Equal(HttpStatusCode.NoContent, device.StatusCode);
        var cookie = Assert.Single(device.Headers.GetValues("Set-Cookie"));
        Assert.StartsWith("sdlk_sessao=", cookie, StringComparison.Ordinal);
        Assert.Contains("httponly", cookie, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("secure", cookie, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("samesite=strict", cookie, StringComparison.OrdinalIgnoreCase);
        var (kind, account) = await UserRowAsync(email);
        Assert.Equal("responsavel", kind);
        Assert.Matches("^[0-9a-f]{32}$", account);
    }

    [Fact]
    public async Task Given_link_already_used_When_confirming_again_Then_400_and_no_new_session()
    {
        // Given
        var email = UserFactory.NewEmail();
        var phone = UserFactory.NewPhone();
        await api.LoginAsync(email, phone);
        var token = api.LastLoginToken(email);

        // When
        var again = await api.CreateApiClient().PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = UserFactory.TestDevice });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, again.StatusCode);
        Assert.False(again.Headers.Contains("Set-Cookie"));
    }

    [Fact]
    public async Task Given_link_older_than_15_minutes_When_confirming_Then_400()
    {
        // Given
        var email = UserFactory.NewEmail();
        var client = api.CreateApiClient();
        await client.PostAsJsonAsync("/api/v1/auth/link", new { email, celular = "+5534999990000" });
        var token = api.LastLoginToken(email);
        api.Clock.Advance(TimeSpan.FromMinutes(16));

        // When
        var confirm = await client.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = "aparelho-1" });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, confirm.StatusCode);
        Assert.False(confirm.Headers.Contains("Set-Cookie"));
    }

    [Fact]
    public async Task Given_unknown_and_known_email_When_requesting_link_Then_same_status_and_body()
    {
        // Given
        var known = (await UserFactory.Responsavel(api)).Email;
        var unknown = UserFactory.NewEmail();
        var client = api.CreateApiClient();

        // When
        var a = await client.PostAsJsonAsync("/api/v1/auth/link", new { email = known, celular = "+5534999990000" });
        var b = await client.PostAsJsonAsync("/api/v1/auth/link", new { email = unknown, celular = "+5534999990000" });

        // Then
        Assert.Equal(a.StatusCode, b.StatusCode);
        Assert.Equal(await a.Content.ReadAsStringAsync(), await b.Content.ReadAsStringAsync());
    }

    [Fact]
    public async Task Given_post_without_origin_When_calling_any_route_Then_403()
    {
        // Given
        var client = api.CreateApiClient(origin: null);

        // When
        var response = await client.PostAsJsonAsync("/api/v1/auth/link", new { email = UserFactory.NewEmail(), celular = "+5534999990000" });

        // Then
        Assert.Equal(HttpStatusCode.Forbidden, response.StatusCode);
    }

    [Fact]
    public async Task Given_logged_in_When_logout_Then_cookie_no_longer_authenticates()
    {
        // Given
        var user = await UserFactory.Responsavel(api);

        // When
        var logout = await user.Client.PostAsync("/api/v1/auth/logout", null);
        var after = await user.Client.PostAsync("/api/v1/auth/logout", null);

        // Then
        Assert.Equal(HttpStatusCode.NoContent, logout.StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, after.StatusCode);
    }

    [Fact]
    public async Task Given_sixth_request_in_a_minute_from_same_ip_When_requesting_link_Then_429()
    {
        // Given
        var client = api.CreateApiClient(ip: "203.0.113.77");
        for (var i = 0; i < 5; i++)
        {
            await client.PostAsJsonAsync("/api/v1/auth/link", new { email = UserFactory.NewEmail(), celular = "+5534999990000" });
        }

        // When
        var sixth = await client.PostAsJsonAsync("/api/v1/auth/link", new { email = UserFactory.NewEmail(), celular = "+5534999990000" });

        // Then
        Assert.Equal(HttpStatusCode.TooManyRequests, sixth.StatusCode);
    }

    private async Task<(string Kind, string Account)> UserRowAsync(string email)
    {
        await using var conn = new NpgsqlConnection(api.Database.OwnerConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select kind, ingestion_account from identity.users where email = @e", conn);
        cmd.Parameters.AddWithValue("e", email);
        await using var reader = await cmd.ExecuteReaderAsync();
        Assert.True(await reader.ReadAsync());
        return (reader.GetString(0), reader.GetString(1));
    }
}
