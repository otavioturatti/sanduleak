using System.Data.Common;
using Microsoft.EntityFrameworkCore.Diagnostics;
using Npgsql;

namespace Sanduleak.Core.Data;

/// <summary>
/// Passa ao PostgreSQL quem é a pessoa, dentro de cada transação e só para ela
/// (<c>set_config(..., true)</c>). As políticas de RLS leem <c>app.user_id</c>.
/// </summary>
public sealed class UserContextInterceptor(ICurrentUser user) : DbTransactionInterceptor
{
    private const string Sql = "select set_config('app.user_id', @u, true)";

    public override DbTransaction TransactionStarted(
        DbConnection connection, TransactionEndEventData eventData, DbTransaction result)
    {
        using var cmd = Command(connection, result);
        cmd.ExecuteNonQuery();
        return result;
    }

    public override async ValueTask<DbTransaction> TransactionStartedAsync(
        DbConnection connection, TransactionEndEventData eventData, DbTransaction result,
        CancellationToken cancellationToken = default)
    {
        await using var cmd = Command(connection, result);
        await cmd.ExecuteNonQueryAsync(cancellationToken);
        return result;
    }

    private DbCommand Command(DbConnection connection, DbTransaction transaction)
    {
        var cmd = connection.CreateCommand();
        cmd.Transaction = transaction;
        cmd.CommandText = Sql;
        cmd.Parameters.Add(new NpgsqlParameter("u", user.Id?.Value.ToString() ?? string.Empty));
        return cmd;
    }
}
