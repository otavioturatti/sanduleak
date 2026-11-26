using Sanduleak.Core.Modules.Notifications;

namespace Sanduleak.Worker;

/// <summary>Envia a fila de avisos a cada 5 segundos.</summary>
public sealed partial class NotificationDispatchService(OutboxDispatcher dispatcher, ILogger<NotificationDispatchService> log)
    : BackgroundService
{
    private static readonly TimeSpan Interval = TimeSpan.FromSeconds(5);

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var timer = new PeriodicTimer(Interval);
        do
        {
            try
            {
                await dispatcher.DispatchOnceAsync(50, stoppingToken);
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                LogFalha(log, ex.GetType().Name);
            }
        }
        while (await timer.WaitForNextTickAsync(stoppingToken));
    }

    [LoggerMessage(Level = LogLevel.Warning, Message = "Envio de avisos falhou ({Tipo}); tenta de novo no próximo ciclo")]
    private static partial void LogFalha(ILogger logger, string tipo);
}
