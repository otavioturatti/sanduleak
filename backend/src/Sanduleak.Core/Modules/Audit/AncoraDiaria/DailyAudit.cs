using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using Microsoft.EntityFrameworkCore;
using Npgsql;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Audit.AncoraDiaria;

/// <summary>Autoridade de carimbo de tempo: devolve um carimbo sobre o hash. Simulador local até o time escolher a real.</summary>
public interface ITimestampAuthority
{
    Task<byte[]> StampAsync(byte[] hash, CancellationToken ct);
}

public sealed record DailyAuditReport(int ChainsChecked, IReadOnlyList<Guid> BrokenChains, bool Anchored);

/// <summary>
/// Simulador do carimbo: "simulador|instante|SHA-256(hash e instante)". Não prova nada para fora (é local); serve para
/// a âncora ter o formato e o lugar certos até a autoridade real entrar.
/// </summary>
public sealed class LocalTimestampAuthority(TimeProvider? clock = null) : ITimestampAuthority
{
    private const string Prefix = "simulador";

    public Task<byte[]> StampAsync(byte[] hash, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(hash);
        var at = (clock ?? TimeProvider.System).GetUtcNow().ToString("O", CultureInfo.InvariantCulture);
        return Task.FromResult(Encoding.UTF8.GetBytes($"{Prefix}|{at}|{Digest(hash, at)}"));
    }

    public static bool Verify(byte[] hash, byte[] token)
    {
        ArgumentNullException.ThrowIfNull(hash);
        ArgumentNullException.ThrowIfNull(token);
        var parts = Encoding.UTF8.GetString(token).Split('|');
        return parts.Length == 3 && parts[0] == Prefix && parts[2] == Digest(hash, parts[1]);
    }

    private static string Digest(byte[] hash, string at) =>
        Convert.ToHexStringLower(SHA256.HashData([.. hash, .. Encoding.UTF8.GetBytes(at)]));
}

/// <summary>
/// Conferência diária do registro (D39): refaz todas as cadeias com o papel que só lê (sanduleak_audit_reader). Cada
/// cadeia quebrada vira evento "auditoria.cadeia_quebrada" (falhou) na cadeia de operação. Depois ancora o dia: a cabeça
/// da cadeia de operação (já com esses eventos) e o carimbo de tempo dela em audit.anchors, uma vez por dia.
/// </summary>
public sealed class DailyAudit(
    string auditReaderConnection, Func<AppDbContext> createWorkerContext, ITimestampAuthority tsa, TimeProvider clock)
{
    public async Task<DailyAuditReport> RunAsync(DateOnly day, CancellationToken ct)
    {
        var chains = new List<Guid>();
        await using (var conn = new NpgsqlConnection(auditReaderConnection))
        {
            await conn.OpenAsync(ct);
            await using var cmd = new NpgsqlCommand("select chain_id from audit.chain_heads order by chain_id", conn);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                chains.Add(r.GetGuid(0));
            }
        }

        var verifier = new AuditChainVerifier(auditReaderConnection);
        var broken = new List<Guid>();
        foreach (var chain in chains)
        {
            if (!(await verifier.VerifyAsync(chain, ct)).Intact)
            {
                broken.Add(chain);
            }
        }

        await using var db = createWorkerContext();
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        var audit = AuditLogs.For(db, clock);
        foreach (var chain in broken)
        {
            await audit.RecordAsync(new AuditEntry(null, null, "auditoria.cadeia_quebrada", chain.ToString(), AuditResult.Falhou), ct);
        }

        var anchored = await AnchorAsync(db, day, ct);
        await tx.CommitAsync(ct);
        return new DailyAuditReport(chains.Count, broken, anchored);
    }

    /// <summary>Âncora do dia; se já existe, não grava outra. Verdadeiro quando o dia fica ancorado.</summary>
    private async Task<bool> AnchorAsync(AppDbContext db, DateOnly day, CancellationToken ct)
    {
        await using (var exists = await db.CommandAsync("select exists (select 1 from audit.anchors where day = @d)", ct))
        {
            exists.Parameters.AddWithValue("d", day);
            if ((bool)(await exists.ExecuteScalarAsync(ct))!)
            {
                return true;
            }
        }

        long seq = 0;
        var hash = new byte[AuditHash.Size];
        await using (var head = await db.CommandAsync(
            "select last_seq, last_hash from audit.chain_heads where chain_id = @c for update", ct))
        {
            head.Parameters.AddWithValue("c", AuditLog.OperationChain);
            await using var r = await head.ExecuteReaderAsync(ct);
            if (await r.ReadAsync(ct))
            {
                (seq, hash) = (r.GetInt64(0), (byte[])r[1]);
            }
        }

        var token = await tsa.StampAsync(hash, ct);
        await using var insert = await db.CommandAsync("""
            insert into audit.anchors (day, last_seq, last_hash, timestamp_token, created_at)
            values (@d, @s, @h, @t, @now)
            on conflict (day) do nothing
            """, ct);
        insert.Parameters.AddWithValue("d", day);
        insert.Parameters.AddWithValue("s", seq);
        insert.Parameters.AddWithValue("h", hash);
        insert.Parameters.AddWithValue("t", token);
        insert.Parameters.AddWithValue("now", clock.GetUtcNow());
        await insert.ExecuteNonQueryAsync(ct);
        return true;
    }
}
