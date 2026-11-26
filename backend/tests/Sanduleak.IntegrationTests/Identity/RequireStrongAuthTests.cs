using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Identity;

/// <summary>
/// O filtro do código do dia na rota de teste /children/{childId}/forte (filtro de criança mais código do dia), com a
/// sessão montada no banco: confirmada hoje ou não, e com ou sem troca de canal nas últimas 24 horas.
/// </summary>
[Collection(BancoCompartilhado.Name)]
public sealed class RequireStrongAuthTests(DatabaseFixture db)
{
    private readonly TestData _data = new(db);

    private async Task<(ChildId Child, UserId Guardian, string Session)> GuardianSessionAsync(DateTimeOffset? strongAuthAt)
    {
        var guardian = await _data.UserAsync("responsavel");
        var child = await _data.ChildAsync(guardian, approved: true);
        var session = Secrets.NewToken();
        await _data.ExecAsync("""
            insert into identity.sessions (id_hash, user_id, device_id, created_at, expires_at, strong_auth_at)
            values (@h, @u, 'aparelho-teste', now(), now() + interval '30 days', @strong)
            """, ("h", Secrets.Hash(session)), ("u", guardian.Value), ("strong", (object?)strongAuthAt ?? DBNull.Value));
        return (child, guardian, session);
    }

    private static async Task<string?> CodeAsync(HttpResponseMessage response) =>
        response.Content.Headers.ContentLength is > 0
            ? (await response.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("type").GetString()
            : null;

    [Fact]
    public async Task Given_no_step_up_today_When_calling_protected_route_Then_403()
    {
        // Given
        var (child, guardian, session) = await GuardianSessionAsync(DateTimeOffset.UtcNow.AddDays(-2));
        await using var host = await FilterHost.StartAsync(db);

        // When
        var response = await host.Client(guardian, session).GetAsync($"/children/{child}/forte");

        // Then
        Assert.Equal(HttpStatusCode.Forbidden, response.StatusCode);
        Assert.EndsWith("/codigo_do_dia", await CodeAsync(response), StringComparison.Ordinal);
        Assert.Empty(await _data.AuditResultsAsync(child));
    }

    [Fact]
    public async Task Given_channel_changed_12_hours_ago_When_calling_Then_423()
    {
        // Given
        var (child, guardian, session) = await GuardianSessionAsync(DateTimeOffset.UtcNow);
        await _data.ExecAsync("""
            insert into identity.channel_changes (id, user_id, channel, changed_at, downloads_locked_until)
            values (gen_random_uuid(), @u, 'celular', now() - interval '12 hours', now() + interval '12 hours')
            """, ("u", guardian.Value));
        await using var host = await FilterHost.StartAsync(db);

        // When
        var response = await host.Client(guardian, session).GetAsync($"/children/{child}/forte");

        // Then
        Assert.Equal((HttpStatusCode)423, response.StatusCode);
        Assert.EndsWith("/downloads_travados", await CodeAsync(response), StringComparison.Ordinal);
        Assert.Empty(await _data.AuditResultsAsync(child));
    }

    [Fact]
    public async Task Given_channel_changed_25_hours_ago_When_calling_with_step_up_Then_passes()
    {
        // Given (a trava de 24 horas já venceu)
        var (child, guardian, session) = await GuardianSessionAsync(DateTimeOffset.UtcNow);
        await _data.ExecAsync("""
            insert into identity.channel_changes (id, user_id, channel, changed_at, downloads_locked_until)
            values (gen_random_uuid(), @u, 'celular', now() - interval '25 hours', now() - interval '1 hour')
            """, ("u", guardian.Value));
        await using var host = await FilterHost.StartAsync(db);

        // When
        var response = await host.Client(guardian, session).GetAsync($"/children/{child}/forte");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }

    [Fact]
    public async Task Given_step_up_today_When_calling_Then_passes()
    {
        // Given
        var (child, guardian, session) = await GuardianSessionAsync(DateTimeOffset.UtcNow);
        await using var host = await FilterHost.StartAsync(db);

        // When
        var response = await host.Client(guardian, session).GetAsync($"/children/{child}/forte");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(["permitido"], await _data.AuditResultsAsync(child));
    }

    [Fact]
    public async Task Given_step_up_on_other_session_of_same_person_When_calling_Then_403()
    {
        // Given (o código do dia vale para a sessão que o confirmou, não para a conta)
        var (child, guardian, _) = await GuardianSessionAsync(DateTimeOffset.UtcNow);
        var other = Secrets.NewToken();
        await _data.ExecAsync("""
            insert into identity.sessions (id_hash, user_id, device_id, created_at, expires_at)
            values (@h, @u, 'outro-aparelho', now(), now() + interval '30 days')
            """, ("h", Secrets.Hash(other)), ("u", guardian.Value));
        await using var host = await FilterHost.StartAsync(db);

        // When
        var response = await host.Client(guardian, other).GetAsync($"/children/{child}/forte");

        // Then
        Assert.Equal(HttpStatusCode.Forbidden, response.StatusCode);
    }
}
