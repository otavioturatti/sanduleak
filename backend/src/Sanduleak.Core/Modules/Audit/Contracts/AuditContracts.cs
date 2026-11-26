using Sanduleak.Core.Data;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Audit.Contracts;

public enum AuditResult
{
    Permitido,
    Negado,
    Falhou,
}

/// <summary>Uma linha do registro de acessos: quem, o quê, sobre qual criança, com qual resultado. Nunca conteúdo clínico.</summary>
public sealed record AuditEntry(UserId? Actor, ChildId? Child, string Action, string? Target, AuditResult Result);

/// <summary>Grava no registro encadeado, dentro da transação corrente (D68: dado e registro juntos, ou nada).</summary>
public interface IAuditLog
{
    Task RecordAsync(AuditEntry entry, CancellationToken ct);
}

public sealed record ChainCheck(bool Intact, long? FirstBrokenSeq);

/// <summary>Refaz a cadeia inteira e diz onde ela quebrou (D39).</summary>
public interface IAuditChainVerifier
{
    Task<ChainCheck> VerifyAsync(Guid chainId, CancellationToken ct);
}

/// <summary>Para quem grava fora de um pedido HTTP (comandos, Worker), com o próprio contexto.</summary>
public static class AuditLogs
{
    public static IAuditLog For(AppDbContext db, TimeProvider clock) => new AuditLog(db, clock);
}
