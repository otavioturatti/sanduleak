namespace Sanduleak.Core.Modules.Documents.Contracts;

/// <summary>Estados do documento no back (desenho, seção 8). No banco, em snake_case.</summary>
public enum DocumentStatus
{
    Recebido,
    Limpando,
    AguardandoLeitura,
    Lendo,
    AguardandoConferencia,
    SemLeituraAutomatica,
    Conferido,
    NaoConfirmado,
    Recusado,
    IndisponivelNoMotor,
}

public static class DocumentStatuses
{
    public static string Code(DocumentStatus status) => status switch
    {
        DocumentStatus.Recebido => "recebido",
        DocumentStatus.Limpando => "limpando",
        DocumentStatus.AguardandoLeitura => "aguardando_leitura",
        DocumentStatus.Lendo => "lendo",
        DocumentStatus.AguardandoConferencia => "aguardando_conferencia",
        DocumentStatus.SemLeituraAutomatica => "sem_leitura_automatica",
        DocumentStatus.Conferido => "conferido",
        DocumentStatus.NaoConfirmado => "nao_confirmado",
        DocumentStatus.Recusado => "recusado",
        _ => "indisponivel_no_motor",
    };

    public static DocumentStatus Parse(string code) =>
        Enum.GetValues<DocumentStatus>().Single(s => Code(s) == code);
}
