using Npgsql;
using Sanduleak.Core.Modules.Audit;
using Sanduleak.Core.Modules.Audit.AncoraDiaria;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Audit;

/// <summary>
/// A conferência diária roda sobre o banco compartilhado, que tem cadeias quebradas de propósito por outros testes:
/// cada teste olha só as cadeias que criou e usa um dia só dele para a âncora.
/// </summary>
[Collection(BancoCompartilhado.Name)]
public sealed class DailyAuditTests(DatabaseFixture db)
{
    private static int _day;

    // Base por execução (o banco é novo a cada execução) mais contador: dois testes nunca caem no mesmo dia.
    private static DateOnly UniqueDay() => new DateOnly(2031, 1, 1).AddDays(Interlocked.Increment(ref _day));

    private async Task<long> DistinctChainsAsync()
    {
        await using var conn = new NpgsqlConnection(db.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select count(*) from audit.chain_heads", conn);
        return (long)(await cmd.ExecuteScalarAsync())!;
    }

    private async Task<byte[]> OperationHeadHashAsync()
    {
        await using var conn = new NpgsqlConnection(db.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(
            "select hash from audit.events where chain_id = @op order by seq desc limit 1", conn);
        cmd.Parameters.AddWithValue("op", AuditLog.OperationChain);
        return (byte[])(await cmd.ExecuteScalarAsync())!;
    }

    private DailyAudit Audit() =>
        new(db.AuditReaderConnection, db.CreateWorkerContext, new LocalTimestampAuthority(), TimeProvider.System);

    private async Task<ChildId> ChainAsync()
    {
        var child = ChildId.New();
        for (var i = 0; i < 3; i++)
        {
            await using var ctx = db.CreateAppContext(null);
            await using var tx = await ctx.Database.BeginTransactionAsync();
            await new AuditLog(ctx, TimeProvider.System)
                .RecordAsync(new AuditEntry(UserId.New(), child, "documento.ver", null, AuditResult.Permitido), CancellationToken.None);
            await tx.CommitAsync();
        }

        return child;
    }

    private async Task<long> AnchorsAsync(DateOnly day)
    {
        await using var conn = new NpgsqlConnection(db.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select count(*) from audit.anchors where day = @d and length(timestamp_token) > 0", conn);
        cmd.Parameters.AddWithValue("d", day);
        return (long)(await cmd.ExecuteScalarAsync())!;
    }

    private async Task<long> BrokenEventsAsync(ChildId chain)
    {
        await using var conn = new NpgsqlConnection(db.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("""
            select count(*) from audit.events
            where chain_id = @op and action = 'auditoria.cadeia_quebrada' and target = @t and result = 'falhou'
            """, conn);
        cmd.Parameters.AddWithValue("op", AuditLog.OperationChain);
        cmd.Parameters.AddWithValue("t", chain.Value.ToString());
        return (long)(await cmd.ExecuteScalarAsync())!;
    }

    [Fact]
    public async Task Given_intact_chains_When_daily_audit_runs_Then_no_broken_and_anchor_saved()
    {
        // Given
        var chain = await ChainAsync();
        var day = UniqueDay();
        var existing = await DistinctChainsAsync();

        // When
        var report = await Audit().RunAsync(day, CancellationToken.None);

        // Then (conferiu todas as cadeias que existiam, inclusive a nova, e ela não está quebrada)
        Assert.DoesNotContain(chain.Value, report.BrokenChains);
        Assert.True(report.ChainsChecked >= existing);
        Assert.True(report.Anchored);
        Assert.Equal(1, await AnchorsAsync(day));
        Assert.Equal(0, await BrokenEventsAsync(chain));
    }

    [Fact]
    public async Task Given_row_altered_by_owner_When_daily_audit_runs_Then_chain_reported_and_operation_event_written()
    {
        // Given (Foco 5: o dono do banco muda a ação de uma linha do registro)
        var chain = await ChainAsync();
        await using (var owner = new NpgsqlConnection(db.OwnerConnection))
        {
            await owner.OpenAsync();
            await using var cmd = new NpgsqlCommand("update audit.events set action = 'documento.apagar' where chain_id = @c and seq = 2", owner);
            cmd.Parameters.AddWithValue("c", chain.Value);
            Assert.Equal(1, await cmd.ExecuteNonQueryAsync());
        }

        var day = UniqueDay();

        // When
        var report = await Audit().RunAsync(day, CancellationToken.None);

        // Then (o alerta vai para a cadeia de operação, e a âncora do dia já inclui esse alerta)
        Assert.Contains(chain.Value, report.BrokenChains);
        Assert.Equal(1, await BrokenEventsAsync(chain));
        await using var reader = new NpgsqlConnection(db.AuditReaderConnection);
        await reader.OpenAsync();
        await using var anchor = new NpgsqlCommand("select last_hash from audit.anchors where day = @d", reader);
        anchor.Parameters.AddWithValue("d", day);
        Assert.Equal(await OperationHeadHashAsync(), (byte[])(await anchor.ExecuteScalarAsync())!);
    }

    [Fact]
    public async Task Given_last_rows_deleted_by_owner_When_daily_audit_runs_Then_chain_reported()
    {
        // Given (revisão final, Important 3: apagar o fim da cadeia deixa o resto consistente; a cabeça denuncia)
        var chain = await ChainAsync();
        await using (var owner = new NpgsqlConnection(db.OwnerConnection))
        {
            await owner.OpenAsync();
            await using var cmd = new NpgsqlCommand("delete from audit.events where chain_id = @c and seq = 3", owner);
            cmd.Parameters.AddWithValue("c", chain.Value);
            Assert.Equal(1, await cmd.ExecuteNonQueryAsync());
        }

        // When
        var report = await Audit().RunAsync(UniqueDay(), CancellationToken.None);

        // Then
        Assert.Contains(chain.Value, report.BrokenChains);
        Assert.Equal(1, await BrokenEventsAsync(chain));
    }

    [Fact]
    public async Task Given_anchor_for_day_exists_When_running_again_Then_no_duplicate()
    {
        // Given
        await ChainAsync();
        var day = UniqueDay();
        await Audit().RunAsync(day, CancellationToken.None);

        // When
        var again = await Audit().RunAsync(day, CancellationToken.None);

        // Then
        Assert.True(again.Anchored);
        Assert.Equal(1, await AnchorsAsync(day));
    }

    [Fact]
    public async Task Given_operation_chain_anchored_When_checking_anchor_Then_matches_head_hash_and_token()
    {
        // Given
        await ChainAsync();
        var day = UniqueDay();

        // When
        await Audit().RunAsync(day, CancellationToken.None);

        // Then (a âncora guarda a cabeça da cadeia de operação e o carimbo dela)
        await using var conn = new NpgsqlConnection(db.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("""
            select a.last_hash, a.timestamp_token from audit.anchors a where a.day = @d
            """, conn);
        cmd.Parameters.AddWithValue("d", day);
        await using var r = await cmd.ExecuteReaderAsync();
        Assert.True(await r.ReadAsync());
        var hash = (byte[])r[0];
        var token = (byte[])r[1];
        await r.DisposeAsync();
        Assert.Equal(await OperationHeadHashAsync(), hash);
        Assert.True(LocalTimestampAuthority.Verify(hash, token));
    }
}
