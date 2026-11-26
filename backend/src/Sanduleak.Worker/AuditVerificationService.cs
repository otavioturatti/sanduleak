using Sanduleak.Core.Modules.Audit.AncoraDiaria;

namespace Sanduleak.Worker;

/// <summary>Uma vez por dia (e uma ao subir), confere todas as cadeias do registro e ancora o dia (D39).</summary>
public sealed partial class AuditVerificationService(DailyAudit audit, TimeProvider clock, ILogger<AuditVerificationService> log)
    : BackgroundService
{
    private static readonly TimeSpan Interval = TimeSpan.FromDays(1);
    private static readonly TimeSpan Brasilia = TimeSpan.FromHours(-3);

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var timer = new PeriodicTimer(Interval);
        do
        {
            try
            {
                var day = DateOnly.FromDateTime(clock.GetUtcNow().ToOffset(Brasilia).DateTime);
                var report = await audit.RunAsync(day, stoppingToken);
                if (report.BrokenChains.Count > 0)
                {
                    LogQuebrada(log, report.BrokenChains.Count, report.ChainsChecked);
                }
                else
                {
                    LogIntacta(log, report.ChainsChecked);
                }
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                LogFalha(log, ex.GetType().Name);
            }
        }
        while (await timer.WaitForNextTickAsync(stoppingToken));
    }

    [LoggerMessage(Level = LogLevel.Information, Message = "Conferência da cadeia: {Quantas} cadeia(s) intacta(s), dia ancorado")]
    private static partial void LogIntacta(ILogger logger, int quantas);

    [LoggerMessage(Level = LogLevel.Critical, Message = "Conferência da cadeia: {Quebradas} de {Quantas} cadeia(s) quebrada(s); alerta gravado na cadeia de operação")]
    private static partial void LogQuebrada(ILogger logger, int quebradas, int quantas);

    [LoggerMessage(Level = LogLevel.Warning, Message = "Conferência da cadeia falhou ({Tipo}); tenta de novo amanhã")]
    private static partial void LogFalha(ILogger logger, string tipo);
}
