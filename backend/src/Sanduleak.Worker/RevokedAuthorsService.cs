using Sanduleak.Core.Modules.Documents;

namespace Sanduleak.Worker;

/// <summary>Uma vez por dia (e uma ao subir), fecha o prazo de 7 dias do autor revogado (D69).</summary>
public sealed partial class RevokedAuthorsService(RevokedAuthors job, ILogger<RevokedAuthorsService> log) : BackgroundService
{
    private static readonly TimeSpan Interval = TimeSpan.FromDays(1);

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var timer = new PeriodicTimer(Interval);
        do
        {
            try
            {
                var marked = await job.MarkUnconfirmedAsync(stoppingToken);
                LogFeito(log, marked);
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                LogFalha(log, ex.GetType().Name);
            }
        }
        while (await timer.WaitForNextTickAsync(stoppingToken));
    }

    [LoggerMessage(Level = LogLevel.Information, Message = "Prazo do revogado: {Quantos} documento(s) não confirmado(s)")]
    private static partial void LogFeito(ILogger logger, int quantos);

    [LoggerMessage(Level = LogLevel.Warning, Message = "Prazo do revogado falhou ({Tipo}); tenta de novo amanhã")]
    private static partial void LogFalha(ILogger logger, string tipo);
}
