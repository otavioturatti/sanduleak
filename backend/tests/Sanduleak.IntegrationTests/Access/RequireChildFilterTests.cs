using System.Net;
using Npgsql;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Access;

[Collection(BancoCompartilhado.Name)]
public sealed class RequireChildFilterTests(DatabaseFixture db)
{
    private readonly TestData _data = new(db);

    [Fact]
    public async Task Given_denied_request_When_filter_runs_Then_404_and_one_audit_event_Negado()
    {
        // Given
        var child = await _data.ChildAsync(await _data.UserAsync("responsavel"), approved: true);
        var stranger = await _data.UserAsync("profissional");
        await using var host = await FilterHost.StartAsync(db);

        // When
        var response = await host.Client(stranger).GetAsync($"/children/{child}/eco");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.Equal(["negado"], await ResultsAsync(child));
    }

    [Fact]
    public async Task Given_allowed_request_When_filter_runs_Then_200_and_one_audit_event_Permitido()
    {
        var guardian = await _data.UserAsync("responsavel");
        var child = await _data.ChildAsync(guardian, approved: true);
        await using var host = await FilterHost.StartAsync(db);

        var response = await host.Client(guardian).GetAsync($"/children/{child}/eco");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(["permitido"], await ResultsAsync(child));
    }

    [Fact]
    public async Task Given_allowed_action_that_throws_When_filter_runs_Then_no_Permitido_event_is_left()
    {
        var guardian = await _data.UserAsync("responsavel");
        var child = await _data.ChildAsync(guardian, approved: true);
        await using var host = await FilterHost.StartAsync(db);

        var response = await host.Client(guardian).GetAsync($"/children/{child}/falha");

        Assert.Equal(HttpStatusCode.InternalServerError, response.StatusCode);
        Assert.Empty(await ResultsAsync(child));
    }

    [Fact]
    public async Task Given_grant_revoked_after_session_started_When_next_request_Then_404()
    {
        // Given
        var child = await _data.ChildAsync(await _data.UserAsync("responsavel"), approved: true);
        var pro = await _data.UserAsync("profissional");
        var grant = await _data.GrantAsync(child, pro, "tudo");
        await using var host = await FilterHost.StartAsync(db);
        var client = host.Client(pro);
        Assert.Equal(HttpStatusCode.OK, (await client.GetAsync($"/children/{child}/eco")).StatusCode);

        // When
        await _data.RevokeAsync(grant);
        var after = await client.GetAsync($"/children/{child}/eco");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, after.StatusCode);
    }

    private async Task<List<string>> ResultsAsync(ChildId child)
    {
        await using var conn = new NpgsqlConnection(db.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select result from audit.events where child = @c order by seq", conn);
        cmd.Parameters.AddWithValue("c", child.Value);
        var results = new List<string>();
        await using var reader = await cmd.ExecuteReaderAsync();
        while (await reader.ReadAsync())
        {
            results.Add(reader.GetString(0));
        }

        return results;
    }
}
