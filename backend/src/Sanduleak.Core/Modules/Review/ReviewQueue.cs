using Microsoft.EntityFrameworkCore;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Review.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Review;

public sealed class ReviewQueue(AppDbContext db, TimeProvider clock) : IReviewQueue
{
    public async Task EnqueueBondAsync(ChildId child, UserId subject, IReadOnlyList<string> evidenceKeys, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("""
            insert into review.queue (id, kind, child_id, subject_id, evidence_keys, status, created_at)
            values (@id, 'vinculo', @c, @s, @keys, 'pendente', @now)
            """, ct);
        cmd.Parameters.AddWithValue("id", Guid.CreateVersion7());
        cmd.Parameters.AddWithValue("c", child.Value);
        cmd.Parameters.AddWithValue("s", subject.Value);
        cmd.Parameters.AddWithValue("keys", evidenceKeys.ToArray());
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        await cmd.ExecuteNonQueryAsync(ct);
    }

    public async Task EnqueueSealAsync(UserId subject, string name, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(name);
        await using var cmd = await db.CommandAsync("""
            insert into review.queue (id, kind, child_id, subject_id, evidence_keys, status, created_at, subject_name)
            select @id, 'selo', null, @s, '{}', 'pendente', @now, @n
            where not exists (select 1 from identity.verifications v where v.user_id = @s and v.valid_until > @now)
            on conflict (subject_id) where kind = 'selo' and status = 'pendente' do nothing
            """, ct);
        cmd.Parameters.AddWithValue("id", Guid.CreateVersion7());
        cmd.Parameters.AddWithValue("s", subject.Value);
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        cmd.Parameters.AddWithValue("n", name);
        await cmd.ExecuteNonQueryAsync(ct);
    }
}

/// <summary>
/// Aprovação de vínculo direta, só para os testes (TestKit). Em uso real, a decisão sai pela fila do time (/review),
/// que grava quem decidiu e apaga a prova. O comando de linha "aprovar-vinculo" foi removido antes do piloto.
/// Roda com o papel sanduleak_review, grava a base da decisão e o evento na cadeia da criança.
/// </summary>
public static class BondApproval
{
    public static async Task ApproveAsync(string reviewConnection, ChildId child, string basis, CancellationToken ct)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(basis);
        await using var db = new AppDbContext(DataSetup.Options(reviewConnection, new FixedCurrentUser(null)));
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        var now = DateTimeOffset.UtcNow;
        await using (var cmd = await db.CommandAsync("""
            update children.guardians set proof_result = 'aprovado', proof_checked_at = @now
            where child_id = @c and proof_result = 'pendente';
            update review.queue set status = 'aprovado', decided_at = @now, basis = @b
            where child_id = @c and kind = 'vinculo' and status = 'pendente';
            """, ct))
        {
            cmd.Parameters.AddWithValue("c", child.Value);
            cmd.Parameters.AddWithValue("now", now);
            cmd.Parameters.AddWithValue("b", basis);
            await cmd.ExecuteNonQueryAsync(ct);
        }

        await AuditLogs.For(db, TimeProvider.System)
            .RecordAsync(new AuditEntry(null, child, "vinculo.aprovar", null, AuditResult.Permitido), ct);
        await tx.CommitAsync(ct);
    }
}
