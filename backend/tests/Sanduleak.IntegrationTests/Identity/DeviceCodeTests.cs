using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Identity;

[Collection(ApiCompartilhada.Name)]
public sealed class DeviceCodeTests(SanduleakApiFactory api)
{
    private async Task<(HttpClient Client, string Token, string Phone)> LinkAsync(string email, string? phone = null)
    {
        phone ??= UserFactory.NewPhone();
        var client = api.CreateApiClient();
        (await client.PostAsJsonAsync("/api/v1/auth/link", new { email, celular = phone })).EnsureSuccessStatusCode();
        return (client, api.LastLoginToken(email), phone);
    }

    [Fact]
    public async Task Given_new_device_When_confirming_link_Then_202_and_code_sent_by_sms_not_email()
    {
        // Given
        var email = UserFactory.NewEmail();
        var (client, token, phone) = await LinkAsync(email);
        var emailsBefore = api.Notifications.Sent.Count(m => m.To == email);

        // When
        var response = await client.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = "aparelho-novo" });

        // Then
        Assert.Equal(HttpStatusCode.Accepted, response.StatusCode);
        var body = await response.Content.ReadFromJsonAsync<JsonElement>();
        Assert.True(body.GetProperty("precisaCodigo").GetBoolean());
        Assert.Equal("sms", body.GetProperty("canal").GetString());
        Assert.Equal(Channel.Sms, api.Notifications.LastTo(phone).Channel);
        Assert.Equal(emailsBefore, api.Notifications.Sent.Count(m => m.To == email));
        Assert.False(response.Headers.Contains("Set-Cookie"));
    }

    [Fact]
    public async Task Given_one_link_When_confirming_on_four_new_devices_Then_only_three_codes_sent()
    {
        // Given (revisão final, Important 6: aparelho novo não vira mais 5 tentativas sem fim)
        var email = UserFactory.NewEmail();
        var (client, token, phone) = await LinkAsync(email);
        var before = api.Notifications.Sent.Count(m => m.To == phone);

        // When
        for (var i = 1; i <= 4; i++)
        {
            Assert.Equal(HttpStatusCode.Accepted,
                (await client.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = $"aparelho-{i}" })).StatusCode);
        }

        // Then
        Assert.Equal(3, api.Notifications.Sent.Count(m => m.To == phone) - before);
    }

    [Fact]
    public async Task Given_valid_code_When_confirming_device_Then_session_opens()
    {
        // Given
        var email = UserFactory.NewEmail();
        var (client, token, phone) = await LinkAsync(email);
        await client.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = "aparelho-novo" });

        // When
        var response = await client.PostAsJsonAsync("/api/v1/auth/device/confirm",
            new { token, deviceId = "aparelho-novo", codigo = api.LastCode(phone) });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        Assert.StartsWith("sdlk_sessao=", Assert.Single(response.Headers.GetValues("Set-Cookie")), StringComparison.Ordinal);
        Assert.Equal(HttpStatusCode.OK, (await client.GetAsync("/api/v1/me/children")).StatusCode);
    }

    [Fact]
    public async Task Given_five_wrong_codes_When_sending_right_code_Then_400_and_no_session()
    {
        // Given
        var email = UserFactory.NewEmail();
        var (client, token, phone) = await LinkAsync(email);
        await client.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = "aparelho-novo" });
        var right = api.LastCode(phone);
        var wrong = right == "000000" ? "111111" : "000000";
        // Cada tentativa de um IP diferente: o limite por IP não esconde o limite por código.
        for (var i = 0; i < 5; i++)
        {
            var miss = await api.CreateApiClient().PostAsJsonAsync("/api/v1/auth/device/confirm", new { token, deviceId = "aparelho-novo", codigo = wrong });
            Assert.Equal(HttpStatusCode.BadRequest, miss.StatusCode);
        }

        // When
        var response = await api.CreateApiClient().PostAsJsonAsync("/api/v1/auth/device/confirm", new { token, deviceId = "aparelho-novo", codigo = right });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.False(response.Headers.Contains("Set-Cookie"));
    }

    [Fact]
    public async Task Given_five_wrong_codes_When_confirming_link_again_on_same_device_Then_no_new_sms_and_right_code_still_400()
    {
        // Given (achado R1-6: pedir de novo não gera outro código nem zera as tentativas)
        var email = UserFactory.NewEmail();
        var (client, token, phone) = await LinkAsync(email);
        await client.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = "aparelho-novo" });
        var right = api.LastCode(phone);
        var wrong = right == "000000" ? "111111" : "000000";
        for (var i = 0; i < 5; i++)
        {
            var miss = await api.CreateApiClient().PostAsJsonAsync("/api/v1/auth/device/confirm", new { token, deviceId = "aparelho-novo", codigo = wrong });
            Assert.Equal(HttpStatusCode.BadRequest, miss.StatusCode);
        }

        var smsBefore = api.Notifications.Sent.Count(m => m.To == phone);

        // When
        var again = await api.CreateApiClient().PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = "aparelho-novo" });
        var response = await api.CreateApiClient().PostAsJsonAsync("/api/v1/auth/device/confirm", new { token, deviceId = "aparelho-novo", codigo = right });

        // Then
        Assert.Equal(HttpStatusCode.Accepted, again.StatusCode);
        Assert.Equal(smsBefore, api.Notifications.Sent.Count(m => m.To == phone));
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.False(response.Headers.Contains("Set-Cookie"));
    }

    [Fact]
    public async Task Given_trusted_device_When_confirming_link_Then_no_code_needed()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        var (client, token, _) = await LinkAsync(user.Email);

        // When
        var response = await client.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = UserFactory.TestDevice });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
    }

    [Fact]
    public async Task Given_step_up_code_When_confirmed_Then_session_has_strong_auth_now()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        Assert.Equal(HttpStatusCode.Accepted, (await user.Client.PostAsJsonAsync("/api/v1/auth/step-up", new { })).StatusCode);

        // When
        var response = await user.Client.PostAsJsonAsync("/api/v1/auth/step-up", new { codigo = api.LastCode(user.Phone) });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select count(*) from identity.sessions where user_id = @u and strong_auth_at is not null", conn);
        cmd.Parameters.AddWithValue("u", user.Id.Value);
        Assert.Equal(1L, (long)(await cmd.ExecuteScalarAsync())!);
    }

    [Fact]
    public async Task Given_wrong_step_up_code_When_confirming_Then_400()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        await user.Client.PostAsJsonAsync("/api/v1/auth/step-up", new { });
        var wrong = api.LastCode(user.Phone) == "000000" ? "111111" : "000000";

        // When
        var response = await user.Client.PostAsJsonAsync("/api/v1/auth/step-up", new { codigo = wrong });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }
}
