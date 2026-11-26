using Npgsql;
using Sanduleak.Core.Modules.Notifications;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Notifications;

[Collection(BancoCompartilhado.Name)]
public sealed class OutboxTests(DatabaseFixture db)
{
    private sealed class Contacts : IContactDirectory
    {
        public Task<string?> FindAsync(UserId user, Channel channel, CancellationToken ct) =>
            Task.FromResult<string?>($"{user}@exemplo.invalid");
    }

    private async Task EnqueueAsync(UserId user, NotificationTemplate template)
    {
        await using var ctx = db.CreateAppContext(user);
        await using var tx = await ctx.Database.BeginTransactionAsync();
        await new Outbox(ctx, TimeProvider.System).EnqueueAsync(user, Channel.Email, template, CancellationToken.None);
        await tx.CommitAsync();
    }

    [Fact]
    public async Task Given_template_with_parameters_When_enqueuing_Then_throws_and_nothing_stored()
    {
        // Given
        var user = UserId.New();

        // When
        await Assert.ThrowsAsync<ArgumentException>(() => EnqueueAsync(user, NotificationTemplate.LinkDeEntrada));

        // Then
        Assert.Equal(0, await CountAsync(user));
    }

    [Fact]
    public async Task Given_pending_outbox_When_dispatching_Then_sender_receives_fixed_text_and_message_is_sent_once()
    {
        // Given
        var user = UserId.New();
        await EnqueueAsync(user, NotificationTemplate.NovidadeNoHistorico);
        var sender = new InMemoryNotificationSender();
        var dispatcher = new OutboxDispatcher(db.CreateWorkerContext, sender, new Contacts(), TimeProvider.System);

        // When
        await dispatcher.DispatchOnceAsync(50, CancellationToken.None);
        await dispatcher.DispatchOnceAsync(50, CancellationToken.None);

        // Then
        var sent = Assert.Single(sender.Sent, s => s.To == $"{user}@exemplo.invalid");
        Assert.Equal("Há uma novidade no histórico. Entre para ver.", sent.Text);
    }

    private async Task<long> CountAsync(UserId user)
    {
        await using var conn = new NpgsqlConnection(db.OwnerConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select count(*) from notify.outbox where user_id = @u", conn);
        cmd.Parameters.AddWithValue("u", user.Value);
        return (long)(await cmd.ExecuteScalarAsync())!;
    }
}
