using Sanduleak.Core.Modules.Documents.Contracts;
using Sanduleak.Core.Modules.Ingestion.Contracts;

namespace Sanduleak.Core.Modules.Documents;

/// <summary>
/// A única porta das transições do documento (v3, seção 10): só para a frente, e os estados finais não saem.
/// Página que falhou não trava: com alguma página lida, o documento vai para a conferência (mapa, Fluxo 1).
/// </summary>
public static class DocumentStateMachine
{
    private static readonly DocumentStatus[] Finals =
    [
        DocumentStatus.Conferido, DocumentStatus.NaoConfirmado, DocumentStatus.Recusado, DocumentStatus.IndisponivelNoMotor,
        DocumentStatus.Descartado,
    ];

    public static DocumentStatus FromModule(IngestionQuery query)
    {
        ArgumentNullException.ThrowIfNull(query);
        return query.Estado switch
        {
            "recebido" => DocumentStatus.Recebido,
            "abrindo" => DocumentStatus.Limpando,
            "aguardando_leitura" => DocumentStatus.AguardandoLeitura,
            "lendo" => DocumentStatus.Lendo,
            "recusado" => DocumentStatus.Recusado,
            "pronto" => query.Paginas!.Any(p => p.Estado == "pronta")
                ? DocumentStatus.AguardandoConferencia
                : DocumentStatus.SemLeituraAutomatica,
            _ => throw new ArgumentOutOfRangeException(nameof(query), "estado fora do contrato"),
        };
    }

    public static bool CanMove(DocumentStatus from, DocumentStatus to)
    {
        if (from == to)
        {
            return true;
        }

        if (Finals.Contains(from))
        {
            return false;
        }

        return to switch
        {
            // Recusa do motor vale de qualquer estado em andamento: tempo_esgotado, memoria_esgotada e
            // pagina_grande_demais chegam depois de aberto (contrato, 8.4).
            DocumentStatus.Recusado => from is DocumentStatus.Recebido or DocumentStatus.Limpando
                or DocumentStatus.AguardandoLeitura or DocumentStatus.Lendo,
            DocumentStatus.IndisponivelNoMotor => true,
            // Descartar (manual, nunca pelo módulo): permitido de qualquer estado não final, nunca a partir de Conferido.
            DocumentStatus.Descartado => true,
            _ => Order(to) > Order(from),
        };
    }

    private static int Order(DocumentStatus status) => status switch
    {
        DocumentStatus.Recebido => 0,
        DocumentStatus.Limpando => 1,
        DocumentStatus.AguardandoLeitura => 2,
        DocumentStatus.Lendo => 3,
        DocumentStatus.AguardandoConferencia or DocumentStatus.SemLeituraAutomatica => 4,
        _ => 5,
    };
}
