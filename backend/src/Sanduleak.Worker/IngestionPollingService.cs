using Sanduleak.Core.Modules.Documents.Acompanhar;

namespace Sanduleak.Worker;

/// <summary>Consulta o motor a cada 2 segundos (contrato 8.2: a aplicação consulta a cada 1 ou 2 segundos).</summary>
public sealed partial class IngestionPollingService(IngestionPoller poller, ILogger<IngestionPollingService> log) : BackgroundService
{
    private static readonly TimeSpan Interval = TimeSpan.FromSeconds(2);

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var timer = new PeriodicTimer(Interval);
        do
        {
            try
            {
                await poller.PollOnceAsync(50, stoppingToken);
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                LogFalha(log, ex.GetType().Name);
            }
        }
        while (await timer.WaitForNextTickAsync(stoppingToken));
    }

    [LoggerMessage(Level = LogLevel.Warning, Message = "Acompanhamento do motor falhou ({Tipo}); tenta de novo no próximo ciclo")]
    private static partial void LogFalha(ILogger logger, string tipo);
}
