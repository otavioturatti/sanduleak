using Microsoft.EntityFrameworkCore;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Documents.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Documents;

/// <summary>
/// Prazo do revogado (D69): o documento que espera conferência e cujo autor perdeu o acesso há mais de 7 dias, sem
/// outra concessão ativa, vira NaoConfirmado. Perder o acesso é a última concessão terminar, revogada ou vencida pela
/// data (o link de visita vence em 24 h); conta a mais recente. Um evento na cadeia da criança por documento. Roda no Worker,
/// uma vez por dia; rodar de novo não muda nada.
/// </summary>
public sealed class RevokedAuthors(Func<AppDbContext> createContext, TimeProvider clock)
{
    public static readonly TimeSpan Deadline = TimeSpan.FromDays(7);

    public async Task<int> MarkUnconfirmedAsync(CancellationToken ct)
    {
        await using var db = createContext();
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        var now = clock.GetUtcNow();
        var marked = new List<(Guid Document, Guid Child)>();
        await using (var cmd = await db.CommandAsync("""
            update documents.documents d set status = 'nao_confirmado', updated_at = @now
            where d.status = 'aguardando_conferencia'
              and (select max(least(coalesce(g.revoked_at, 'infinity'), coalesce(g.expires_at, 'infinity')))
                   from access.grants g
                   where g.child_id = d.child_id and g.grantee_id = d.uploaded_by) < @limit
              and not exists (select 1 from access.grants g
                              where g.child_id = d.child_id and g.grantee_id = d.uploaded_by
                                and g.revoked_at is null and (g.expires_at is null or g.expires_at > @now))
            returning d.id, d.child_id
            """, ct))
        {
            cmd.Parameters.AddWithValue("now", now);
            cmd.Parameters.AddWithValue("limit", now - Deadline);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                marked.Add((r.GetGuid(0), r.GetGuid(1)));
            }
        }

        var audit = AuditLogs.For(db, clock);
        foreach (var (document, child) in marked)
        {
            await audit.RecordAsync(new AuditEntry(null, new ChildId(child),
                "documento." + DocumentStatuses.Code(DocumentStatus.NaoConfirmado), document.ToString(), AuditResult.Permitido), ct);
        }

        await tx.CommitAsync(ct);
        return marked.Count;
    }
}
