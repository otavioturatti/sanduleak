using System.Globalization;
using Sanduleak.Core.Modules.Notifications.Contracts;

namespace Sanduleak.Core.Modules.Notifications;

/// <summary>
/// Simulador do ponto de saída de avisos: grava cada mensagem num arquivo da pasta configurada
/// (padrão deploy/caixa-de-saida, fora do git). Nunca escreve no log.
/// </summary>
public sealed class FileNotificationSender(string folder, TimeProvider clock) : INotificationSender
{
    public async Task SendAsync(Channel channel, string to, string text, CancellationToken ct)
    {
        Directory.CreateDirectory(folder);
        var name = string.Create(CultureInfo.InvariantCulture,
            $"{clock.GetUtcNow():yyyyMMddHHmmssfff}-{Guid.CreateVersion7():N}.txt");
        await File.WriteAllTextAsync(Path.Combine(folder, name),
            $"canal: {(channel == Channel.Email ? "email" : "sms")}\npara: {to}\n\n{text}\n", ct);
    }
}
