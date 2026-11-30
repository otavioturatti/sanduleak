using System.Net.Http.Json;
using Npgsql;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Identity;

/// <summary>
/// Dispositivo compartilhado: atributo escolhido no momento do login, não amarrado ao tipo de conta. Marcada, a
/// sessão nasce com duração bem mais curta que os 30 dias de sempre.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class SessaoCompartilhadaTests(SanduleakApiFactory api)
{
    private async Task<TimeSpan> SessionDurationAsync(string email)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("""
            select s.expires_at - s.created_at, s.shared_device from identity.sessions s
            join identity.users u on u.id = s.user_id where u.email = @e order by s.created_at desc limit 1
            """, conn);
        cmd.Parameters.AddWithValue("e", email);
        await using var r = await cmd.ExecuteReaderAsync();
        Assert.True(await r.ReadAsync());
        return r.GetFieldValue<TimeSpan>(0);
    }

    [Fact]
    public async Task Given_trusted_device_marked_shared_When_confirming_link_Then_session_duration_is_short()
    {
        // Given (o relógio avança para a sessão nova ficar depois da do primeiro login, por created_at)
        var user = await UserFactory.Responsavel(api);
        api.Clock.Advance(TimeSpan.FromSeconds(1));
        var client = api.CreateApiClient();
        await client.PostAsJsonAsync("/api/v1/auth/link", new { email = user.Email, celular = user.Phone });
        var token = api.LastLoginToken(user.Email);

        // When
        var response = await client.PostAsJsonAsync("/api/v1/auth/link/confirm",
            new { token, deviceId = UserFactory.TestDevice, dispositivoCompartilhado = true });

        // Then
        response.EnsureSuccessStatusCode();
        var duration = await SessionDurationAsync(user.Email);
        Assert.True(duration <= TimeSpan.FromHours(8), $"esperava sessão curta, veio {duration}");
    }

    [Fact]
    public async Task Given_trusted_device_not_marked_shared_When_confirming_link_Then_session_duration_stays_30_days()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        api.Clock.Advance(TimeSpan.FromSeconds(1));
        var client = api.CreateApiClient();
        await client.PostAsJsonAsync("/api/v1/auth/link", new { email = user.Email, celular = user.Phone });
        var token = api.LastLoginToken(user.Email);

        // When
        var response = await client.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = UserFactory.TestDevice });

        // Then
        response.EnsureSuccessStatusCode();
        var duration = await SessionDurationAsync(user.Email);
        Assert.True(duration >= TimeSpan.FromDays(29), $"esperava sessão de 30 dias, veio {duration}");
    }
}
