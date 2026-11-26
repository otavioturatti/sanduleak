using Microsoft.EntityFrameworkCore;
using Npgsql;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Data;

[Collection(BancoCompartilhado.Name)]
public sealed class UserContextTests(DatabaseFixture db)
{
    [Fact]
    public async Task Given_transaction_with_user_When_reading_setting_Then_returns_user_id()
    {
        // Given
        var user = UserId.New();
        await using var ctx = db.CreateAppContext(user);
        await using var tx = await ctx.Database.BeginTransactionAsync();

        // When
        var setting = await ctx.Database
            .SqlQueryRaw<string>("select current_setting('app.user_id', true) as \"Value\"")
            .SingleAsync();

        // Then
        Assert.Equal(user.Value.ToString(), setting);
    }

    [Fact]
    public async Task Given_no_transaction_When_reading_setting_Then_is_empty()
    {
        // Given
        await using var ctx = db.CreateAppContext(UserId.New());

        // When
        var setting = await ctx.Database
            .SqlQueryRaw<string>("select coalesce(current_setting('app.user_id', true), '') as \"Value\"")
            .SingleAsync();

        // Then
        Assert.Equal(string.Empty, setting);
    }

    [Fact]
    public async Task Given_app_role_When_inspecting_pg_roles_Then_not_superuser_not_bypassrls_not_owner_of_any_table()
    {
        // Given
        await using var conn = new NpgsqlConnection(db.AppConnection);
        await conn.OpenAsync();

        // When
        await using var cmd = new NpgsqlCommand("""
            select r.rolsuper, r.rolbypassrls,
                   (select count(*) from pg_tables t where t.tableowner = current_user)
            from pg_roles r where r.rolname = current_user
            """, conn);
        await using var reader = await cmd.ExecuteReaderAsync();
        await reader.ReadAsync();

        // Then
        Assert.False(reader.GetBoolean(0));
        Assert.False(reader.GetBoolean(1));
        Assert.Equal(0, reader.GetInt64(2));
    }
}
