using System.Data.Common;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Storage;
using Npgsql;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;

namespace Sanduleak.Core.Modules.Audit;

/// <summary>
/// Registro encadeado: uma cadeia por criança e a de operação (Guid.Empty). A cabeça da cadeia é travada
/// com FOR UPDATE, então gravações simultâneas na mesma cadeia saem em sequência, sem buraco.
/// </summary>
public sealed class AuditLog(AppDbContext db, TimeProvider clock) : IAuditLog
{
    public static readonly Guid OperationChain = Guid.Empty;

    public async Task RecordAsync(AuditEntry entry, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(entry);
        var tx = db.Database.CurrentTransaction?.GetDbTransaction()
            ?? throw new InvalidOperationException("o registro de acessos precisa da transação da ação (D68)");
        var conn = tx.Connection!;
        var chain = entry.Child?.Value ?? OperationChain;
        var at = AuditHash.Truncate(clock.GetUtcNow());

        await using (var head = Command(conn, tx, """
            insert into audit.chain_heads (chain_id, last_seq, last_hash) values (@c, 0, @zero)
            on conflict (chain_id) do nothing
            """))
        {
            head.Parameters.AddWithValue("c", chain);
            head.Parameters.AddWithValue("zero", new byte[AuditHash.Size]);
            await head.ExecuteNonQueryAsync(ct);
        }

        long lastSeq;
        byte[] lastHash;
        await using (var select = Command(conn, tx, "select last_seq, last_hash from audit.chain_heads where chain_id = @c for update"))
        {
            select.Parameters.AddWithValue("c", chain);
            await using var reader = await select.ExecuteReaderAsync(ct);
            await reader.ReadAsync(ct);
            lastSeq = reader.GetInt64(0);
            lastHash = (byte[])reader[1];
        }

        var seq = lastSeq + 1;
        var hash = AuditHash.Compute(lastHash, seq, at, entry);
        await using var insert = Command(conn, tx, """
            insert into audit.events (chain_id, seq, at, actor, child, action, target, result, prev_hash, hash)
            values (@c, @seq, @at, @actor, @child, @action, @target, @result, @prev, @hash);
            update audit.chain_heads set last_seq = @seq, last_hash = @hash where chain_id = @c;
            """);
        insert.Parameters.AddWithValue("c", chain);
        insert.Parameters.AddWithValue("seq", seq);
        insert.Parameters.AddWithValue("at", at);
        insert.Parameters.AddWithValue("actor", (object?)entry.Actor?.Value ?? DBNull.Value);
        insert.Parameters.AddWithValue("child", (object?)entry.Child?.Value ?? DBNull.Value);
        insert.Parameters.AddWithValue("action", entry.Action);
        insert.Parameters.AddWithValue("target", (object?)entry.Target ?? DBNull.Value);
        insert.Parameters.AddWithValue("result", AuditHash.ResultText(entry.Result));
        insert.Parameters.AddWithValue("prev", lastHash);
        insert.Parameters.AddWithValue("hash", hash);
        await insert.ExecuteNonQueryAsync(ct);
    }

    private static NpgsqlCommand Command(DbConnection conn, DbTransaction tx, string sql) =>
        new(sql, (NpgsqlConnection)conn, (NpgsqlTransaction)tx);
}
