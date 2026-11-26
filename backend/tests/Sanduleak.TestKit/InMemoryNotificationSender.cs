using System.Collections.Concurrent;
using Sanduleak.Core.Modules.Notifications.Contracts;

namespace Sanduleak.TestKit;

/// <summary>Fake do ponto de saída de avisos: guarda o que seria enviado, para o teste ler o link ou o código.</summary>
public sealed class InMemoryNotificationSender : INotificationSender
{
    private readonly ConcurrentQueue<SentMessage> _sent = new();

    public IReadOnlyCollection<SentMessage> Sent => _sent.ToArray();

    public Task SendAsync(Channel channel, string to, string text, CancellationToken ct)
    {
        _sent.Enqueue(new SentMessage(channel, to, text));
        return Task.CompletedTask;
    }

    public SentMessage LastTo(string to) => _sent.Last(m => m.To == to);
}

public sealed record SentMessage(Channel Channel, string To, string Text);
