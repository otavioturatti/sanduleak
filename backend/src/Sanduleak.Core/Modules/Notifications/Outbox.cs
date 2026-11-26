using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Storage;
using Npgsql;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Notifications;

public sealed class Outbox(AppDbContext db, TimeProvider clock) : IOutbox
{
    public async Task EnqueueAsync(UserId user, Channel channel, NotificationTemplate template, CancellationToken ct)
    {
        if (Templates.AllowedParameters(template).Count > 0)
        {
            throw new ArgumentException("modelo com parâmetro não passa pela fila: o segredo não pode ficar gravado", nameof(template));
        }

        var tx = (NpgsqlTransaction)(db.Database.CurrentTransaction?.GetDbTransaction()
            ?? throw new InvalidOperationException("a fila de avisos precisa da transação da ação"));
        await using var cmd = new NpgsqlCommand("""
            insert into notify.outbox (id, user_id, channel, template, created_at)
            values (@id, @u, @ch, @t, @at)
            """, tx.Connection, tx);
        cmd.Parameters.AddWithValue("id", Guid.CreateVersion7());
        cmd.Parameters.AddWithValue("u", user.Value);
        cmd.Parameters.AddWithValue("ch", ChannelCode(channel));
        cmd.Parameters.AddWithValue("t", Templates.Code(template));
        cmd.Parameters.AddWithValue("at", clock.GetUtcNow());
        await cmd.ExecuteNonQueryAsync(ct);
    }

    internal static string ChannelCode(Channel channel) => channel == Channel.Email ? "email" : "sms";

    internal static Channel ParseChannel(string code) => code == "email" ? Channel.Email : Channel.Sms;
}

/// <summary>Envia os avisos pendentes. Várias instâncias do Worker dividem a fila (FOR UPDATE SKIP LOCKED).</summary>
public sealed class OutboxDispatcher(
    Func<AppDbContext> createContext, INotificationSender sender, IContactDirectory contacts, TimeProvider clock)
{
    public async Task<int> DispatchOnceAsync(int batchSize, CancellationToken ct)
    {
        await using var db = createContext();
        await using var transaction = await db.Database.BeginTransactionAsync(ct);
        var tx = (NpgsqlTransaction)transaction.GetDbTransaction();

        var pending = new List<(Guid Id, UserId User, Channel Channel, NotificationTemplate Template)>();
        await using (var select = new NpgsqlCommand("""
            select id, user_id, channel, template from notify.outbox
            where sent_at is null order by created_at limit @n for update skip locked
            """, tx.Connection, tx))
        {
            select.Parameters.AddWithValue("n", batchSize);
            await using var reader = await select.ExecuteReaderAsync(ct);
            while (await reader.ReadAsync(ct))
            {
                pending.Add((reader.GetGuid(0), new UserId(reader.GetGuid(1)),
                    Outbox.ParseChannel(reader.GetString(2)), Templates.Parse(reader.GetString(3))));
            }
        }

        foreach (var (id, user, channel, template) in pending)
        {
            var to = await contacts.FindAsync(user, channel, ct);
            if (to is not null)
            {
                await sender.SendAsync(channel, to, Templates.Render(template, new Dictionary<string, string>()), ct);
            }

            await using var done = new NpgsqlCommand("update notify.outbox set sent_at = @at where id = @id", tx.Connection, tx);
            done.Parameters.AddWithValue("at", clock.GetUtcNow());
            done.Parameters.AddWithValue("id", id);
            await done.ExecuteNonQueryAsync(ct);
        }

        await transaction.CommitAsync(ct);
        return pending.Count;
    }
}
