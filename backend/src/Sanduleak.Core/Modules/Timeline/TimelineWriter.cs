using Microsoft.EntityFrameworkCore;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Timeline.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Timeline;

public sealed class TimelineWriter(AppDbContext db, TimeProvider clock) : ITimeline
{
    public async Task RecordConferidoAsync(ChildId child, Guid documentId, UserId author, bool hasResults, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("""
            insert into timeline.entries (id, child_id, kind, document_id, author_id, created_at)
            values (@id, @c, @k, @d, @a, @now)
            """, ct);
        cmd.Parameters.AddWithValue("id", Guid.CreateVersion7());
        cmd.Parameters.AddWithValue("c", child.Value);
        cmd.Parameters.AddWithValue("k", hasResults ? "exame" : "documento");
        cmd.Parameters.AddWithValue("d", documentId);
        cmd.Parameters.AddWithValue("a", author.Value);
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        await cmd.ExecuteNonQueryAsync(ct);
    }

    public async Task RecordManualAsync(ChildId child, Guid documentId, UserId author, DateOnly date, string type, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("""
            insert into timeline.entries (id, child_id, kind, document_id, author_id, created_at, informed_date, informed_type)
            values (@id, @c, 'manual', @d, @a, @now, @date, @type)
            """, ct);
        cmd.Parameters.AddWithValue("id", Guid.CreateVersion7());
        cmd.Parameters.AddWithValue("c", child.Value);
        cmd.Parameters.AddWithValue("d", documentId);
        cmd.Parameters.AddWithValue("a", author.Value);
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        cmd.Parameters.AddWithValue("date", date);
        cmd.Parameters.AddWithValue("type", type);
        await cmd.ExecuteNonQueryAsync(ct);
    }
}
