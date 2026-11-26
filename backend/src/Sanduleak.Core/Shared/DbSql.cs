using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Storage;
using Npgsql;
using Sanduleak.Core.Data;

namespace Sanduleak.Core.Shared;

/// <summary>SQL parametrizado na conexão e na transação corrente do contexto.</summary>
public static class DbSql
{
    public static async Task<NpgsqlCommand> CommandAsync(this AppDbContext db, string sql, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(db);
        var conn = (NpgsqlConnection)db.Database.GetDbConnection();
        // Abre só se fechada: uma abertura por vez, para ReleaseConnectionAsync conseguir devolver a conexão ao pool.
        if (conn.State != System.Data.ConnectionState.Open)
        {
            await db.Database.OpenConnectionAsync(ct);
        }

        var tx = db.Database.CurrentTransaction?.GetDbTransaction() as NpgsqlTransaction;
        return new NpgsqlCommand(sql, conn, tx);
    }

    /// <summary>Devolve a conexão ao pool (fora de transação), antes de uma chamada lenta para fora.</summary>
    public static async Task ReleaseConnectionAsync(this AppDbContext db)
    {
        ArgumentNullException.ThrowIfNull(db);
        if (db.Database.CurrentTransaction is null && db.Database.GetDbConnection().State == System.Data.ConnectionState.Open)
        {
            await db.Database.CloseConnectionAsync();
        }
    }
}
