using System.Net;
using Npgsql;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Access;

/// <summary>
/// O childId da rota só vira criança se ela existir (validação do back, R2-3): id inventado dá 404 sem registro, e
/// nenhuma cadeia nova nasce no registro de acessos. A criança que existe, sem acesso, continua com a negação na cadeia
/// dela (provado rota a rota em MatrixEndToEndTests).
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class ChildResolverTests(SanduleakApiFactory api)
{
    [Fact]
    public async Task Given_logged_account_When_calling_child_route_with_unknown_ids_Then_404_and_nothing_recorded()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        var ids = Enumerable.Range(0, 3).Select(_ => Guid.NewGuid()).ToArray();

        // When (cada id duas vezes)
        var statuses = new List<HttpStatusCode>();
        foreach (var id in ids.Concat(ids))
        {
            statuses.Add((await user.Client.GetAsync($"/api/v1/children/{id}/about")).StatusCode);
        }

        // Then
        Assert.All(statuses, s => Assert.Equal(HttpStatusCode.NotFound, s));
        Assert.Equal(0, await AuditCountAsync("select count(*) from audit.chain_heads where chain_id = any(@ids)", ids));
        Assert.Equal(0, await AuditCountAsync("select count(*) from audit.events where chain_id = any(@ids) or child = any(@ids)", ids));
    }

    private async Task<long> AuditCountAsync(string sql, Guid[] ids)
    {
        await using var conn = new NpgsqlConnection(api.Database.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(sql, conn);
        cmd.Parameters.AddWithValue("ids", ids);
        return (long)(await cmd.ExecuteScalarAsync())!;
    }
}
