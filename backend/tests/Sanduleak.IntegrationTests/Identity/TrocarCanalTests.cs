using System.Net;
using System.Net.Http.Json;
using Npgsql;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Identity;

[Collection(ApiCompartilhada.Name)]
public sealed class TrocarCanalTests(SanduleakApiFactory api)
{
    [Fact]
    public async Task Given_logged_user_When_changing_phone_Then_new_phone_saved_old_contact_notified_and_downloads_locked_24h()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        var newPhone = UserFactory.NewPhone();

        // When
        var response = await user.Client.PostAsJsonAsync("/api/v1/auth/channel", new { canal = "celular", novoValor = newPhone });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        var (phone, lockedUntil) = await RowAsync(user.Id.Value);
        Assert.Equal(newPhone, phone);
        Assert.Equal(api.Clock.GetUtcNow().AddHours(24), lockedUntil);
        var notice = api.Notifications.LastTo(user.Phone);
        Assert.Equal(Channel.Sms, notice.Channel);
        Assert.Equal(Templates.Render(NotificationTemplate.CanalTrocado, new Dictionary<string, string>()), notice.Text);
    }

    [Fact]
    public async Task Given_new_value_already_used_by_other_user_When_changing_Then_409_and_nothing_changed()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        var other = await UserFactory.Responsavel(api);

        // When
        var response = await user.Client.PostAsJsonAsync("/api/v1/auth/channel", new { canal = "email", novoValor = other.Email });

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        var (phone, lockedUntil) = await RowAsync(user.Id.Value);
        Assert.Equal(user.Phone, phone);
        Assert.Null(lockedUntil);
    }

    [Theory]
    [InlineData("celular", "12345")]
    [InlineData("email", "sem-arroba")]
    [InlineData("fax", "+5534999990000")]
    public async Task Given_invalid_value_or_channel_When_changing_Then_400(string canal, string novoValor)
    {
        // Given
        var user = await UserFactory.Responsavel(api);

        // When
        var response = await user.Client.PostAsJsonAsync("/api/v1/auth/channel", new { canal, novoValor });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Given_email_changed_today_When_changing_phone_Then_409_and_phone_kept()
    {
        // Given (revisão final, Important 1: uma sessão sozinha não troca os dois canais e toma a conta)
        var user = await UserFactory.Responsavel(api);
        Assert.Equal(HttpStatusCode.NoContent,
            (await user.Client.PostAsJsonAsync("/api/v1/auth/channel", new { canal = "email", novoValor = UserFactory.NewEmail() })).StatusCode);

        // When
        var response = await user.Client.PostAsJsonAsync("/api/v1/auth/channel", new { canal = "celular", novoValor = UserFactory.NewPhone() });

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        Assert.Equal(user.Phone, (await RowAsync(user.Id.Value)).Phone);
    }

    private async Task<(string Phone, DateTimeOffset? LockedUntil)> RowAsync(Guid user)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("""
            select u.phone, (select max(c.downloads_locked_until) from identity.channel_changes c where c.user_id = u.id)
            from identity.users u where u.id = @u
            """, conn);
        cmd.Parameters.AddWithValue("u", user);
        await using var r = await cmd.ExecuteReaderAsync();
        await r.ReadAsync();
        return (r.GetString(0), r.IsDBNull(1) ? null : r.GetFieldValue<DateTimeOffset>(1));
    }
}
