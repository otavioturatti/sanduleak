using Npgsql;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests;

/// <summary>
/// Uma transação aberta como sanduleak_app, com as variáveis que a API define (app.user_id e, no convite e no link de
/// visita, o hash do token). Serve para provar a segunda barreira com SQL escrito à mão, sem o filtro das rotas.
/// Sem CommitAsync, o descarte desfaz tudo.
/// </summary>
public sealed class ComoApp : IAsyncDisposable
{
    private readonly NpgsqlConnection _conn;
    private readonly NpgsqlTransaction _tx;

    private ComoApp(NpgsqlConnection conn, NpgsqlTransaction tx) => (_conn, _tx) = (conn, tx);

    public static async Task<ComoApp> BeginAsync(DatabaseFixture db, UserId user, params (string Name, string Value)[] settings)
    {
        ArgumentNullException.ThrowIfNull(db);
        ArgumentNullException.ThrowIfNull(settings);
        var conn = new NpgsqlConnection(db.AppConnection);
        await conn.OpenAsync();
        var app = new ComoApp(conn, await conn.BeginTransactionAsync());
        foreach (var (name, value) in settings.Prepend(("app.user_id", user.Value.ToString())))
        {
            await app.ScalarAsync("select set_config(@n, @v, true)", ("n", name), ("v", value));
        }

        return app;
    }

    public async Task<int> ExecAsync(string sql, params (string Name, object? Value)[] parameters)
    {
        await using var cmd = Command(sql, parameters);
        return await cmd.ExecuteNonQueryAsync();
    }

    public async Task<object?> ScalarAsync(string sql, params (string Name, object? Value)[] parameters)
    {
        await using var cmd = Command(sql, parameters);
        var result = await cmd.ExecuteScalarAsync();
        return result is DBNull ? null : result;
    }

    public Task CommitAsync() => _tx.CommitAsync();

    public async ValueTask DisposeAsync()
    {
        await _tx.DisposeAsync();
        await _conn.DisposeAsync();
    }

    private NpgsqlCommand Command(string sql, (string Name, object? Value)[] parameters)
    {
        ArgumentNullException.ThrowIfNull(parameters);
        var cmd = new NpgsqlCommand(sql, _conn, _tx);
        foreach (var (name, value) in parameters)
        {
            cmd.Parameters.AddWithValue(name, value ?? DBNull.Value);
        }

        return cmd;
    }
}
