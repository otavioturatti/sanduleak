using Npgsql;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Audit;

/// <summary>Refaz a cadeia com o papel que só lê o registro (sanduleak_audit_reader).</summary>
public sealed class AuditChainVerifier(string auditReaderConnection) : IAuditChainVerifier
{
    public async Task<ChainCheck> VerifyAsync(Guid chainId, CancellationToken ct)
    {
        await using var conn = new NpgsqlConnection(auditReaderConnection);
        await conn.OpenAsync(ct);
        await using var cmd = new NpgsqlCommand("""
            select seq, at, actor, child, action, target, result, prev_hash, hash
            from audit.events where chain_id = @c order by seq
            """, conn);
        cmd.Parameters.AddWithValue("c", chainId);
        await using var reader = await cmd.ExecuteReaderAsync(ct);

        var expectedSeq = 1L;
        var prev = new byte[AuditHash.Size];
        while (await reader.ReadAsync(ct))
        {
            var seq = reader.GetInt64(0);
            var entry = new AuditEntry(
                reader.IsDBNull(2) ? null : new UserId(reader.GetGuid(2)),
                reader.IsDBNull(3) ? null : new ChildId(reader.GetGuid(3)),
                reader.GetString(4),
                reader.IsDBNull(5) ? null : reader.GetString(5),
                ParseResult(reader.GetString(6)));
            var at = new DateTimeOffset(reader.GetDateTime(1), TimeSpan.Zero);
            var storedPrev = (byte[])reader[7];
            var stored = (byte[])reader[8];
            if (seq != expectedSeq || !storedPrev.AsSpan().SequenceEqual(prev)
                || !stored.AsSpan().SequenceEqual(AuditHash.Compute(prev, seq, at, entry)))
            {
                return new ChainCheck(false, seq);
            }

            prev = stored;
            expectedSeq++;
        }

        await reader.DisposeAsync();

        // Apagar as últimas linhas deixa o resto consistente: a cabeça guardada (último seq e hash) denuncia.
        await using var head = new NpgsqlCommand("select last_seq, last_hash from audit.chain_heads where chain_id = @c", conn);
        head.Parameters.AddWithValue("c", chainId);
        await using var h = await head.ExecuteReaderAsync(ct);
        if (await h.ReadAsync(ct) && (h.GetInt64(0) != expectedSeq - 1 || !((byte[])h[1]).AsSpan().SequenceEqual(prev)))
        {
            return new ChainCheck(false, expectedSeq);
        }

        return new ChainCheck(true, null);
    }

    private static AuditResult ParseResult(string text) => text switch
    {
        "permitido" => AuditResult.Permitido,
        "negado" => AuditResult.Negado,
        _ => AuditResult.Falhou,
    };
}
