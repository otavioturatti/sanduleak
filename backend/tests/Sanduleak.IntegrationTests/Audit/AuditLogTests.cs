using Npgsql;
using Sanduleak.Core.Modules.Audit;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Audit;

[Collection(BancoCompartilhado.Name)]
public sealed class AuditLogTests(DatabaseFixture db)
{
    private static AuditEntry Entry(ChildId child, string action = "documento.ver") =>
        new(UserId.New(), child, action, null, AuditResult.Permitido);

    private async Task RecordAsync(AuditEntry entry)
    {
        await using var ctx = db.CreateAppContext(entry.Actor);
        await using var tx = await ctx.Database.BeginTransactionAsync();
        await new AuditLog(ctx, TimeProvider.System).RecordAsync(entry, CancellationToken.None);
        await tx.CommitAsync();
    }

    private Task<ChainCheck> VerifyAsync(Guid chain) =>
        new AuditChainVerifier(db.AuditReaderConnection).VerifyAsync(chain, CancellationToken.None);

    [Fact]
    public async Task Given_three_events_When_verifying_Then_intact()
    {
        // Given
        var child = ChildId.New();
        for (var i = 0; i < 3; i++)
        {
            await RecordAsync(Entry(child));
        }

        // When
        var check = await VerifyAsync(child.Value);

        // Then
        Assert.True(check.Intact);
        Assert.Null(check.FirstBrokenSeq);
    }

    [Fact]
    public async Task Given_event_tampered_by_owner_When_verifying_Then_reports_first_broken_seq()
    {
        // Given
        var child = ChildId.New();
        for (var i = 0; i < 3; i++)
        {
            await RecordAsync(Entry(child));
        }

        await using (var owner = new NpgsqlConnection(db.OwnerConnection))
        {
            await owner.OpenAsync();
            await using var cmd = new NpgsqlCommand(
                "update audit.events set action = 'adulterado' where chain_id = @c and seq = 2", owner);
            cmd.Parameters.AddWithValue("c", child.Value);
            await cmd.ExecuteNonQueryAsync();
        }

        // When
        var check = await VerifyAsync(child.Value);

        // Then
        Assert.False(check.Intact);
        Assert.Equal(2, check.FirstBrokenSeq);
    }

    [Theory]
    [InlineData("update audit.events set action = 'x'")]
    [InlineData("delete from audit.events")]
    public async Task Given_app_role_When_update_or_delete_on_events_Then_permission_denied(string sql)
    {
        // Given
        await RecordAsync(Entry(ChildId.New()));
        await using var app = new NpgsqlConnection(db.AppConnection);
        await app.OpenAsync();

        // When
        var error = await Assert.ThrowsAsync<PostgresException>(() => new NpgsqlCommand(sql, app).ExecuteNonQueryAsync());

        // Then
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, error.SqlState);
    }

    [Fact]
    public async Task Given_ten_parallel_records_on_same_chain_When_done_Then_seq_is_1_to_10_and_chain_intact()
    {
        // Given
        var child = ChildId.New();

        // When
        await Task.WhenAll(Enumerable.Range(0, 10).Select(_ => RecordAsync(Entry(child))));

        // Then
        var seqs = new List<long>();
        await using (var reader = new NpgsqlConnection(db.AuditReaderConnection))
        {
            await reader.OpenAsync();
            await using var cmd = new NpgsqlCommand("select seq from audit.events where chain_id = @c order by seq", reader);
            cmd.Parameters.AddWithValue("c", child.Value);
            await using var rows = await cmd.ExecuteReaderAsync();
            while (await rows.ReadAsync())
            {
                seqs.Add(rows.GetInt64(0));
            }
        }

        Assert.Equal(Enumerable.Range(1, 10).Select(i => (long)i), seqs);
        Assert.True((await VerifyAsync(child.Value)).Intact);
    }
}
