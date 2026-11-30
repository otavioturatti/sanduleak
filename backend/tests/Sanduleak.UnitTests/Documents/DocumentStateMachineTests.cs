using Sanduleak.Core.Modules.Documents;
using Sanduleak.Core.Modules.Documents.Contracts;
using Sanduleak.TestKit;

namespace Sanduleak.UnitTests.Documents;

public sealed class DocumentStateMachineTests
{
    public static TheoryData<string, DocumentStatus> ModuleStates => new()
    {
        { "recebido", DocumentStatus.Recebido },
        { "abrindo", DocumentStatus.Limpando },
        { "aguardando_leitura", DocumentStatus.AguardandoLeitura },
        { "lendo", DocumentStatus.Lendo },
        { "recusado", DocumentStatus.Recusado },
    };

    [Theory]
    [MemberData(nameof(ModuleStates))]
    public void Given_module_state_When_mapping_Then_expected_status(string estado, DocumentStatus expected)
    {
        var query = estado switch
        {
            "recebido" => IngestionQueryFactory.Recebido("p"),
            "abrindo" => IngestionQueryFactory.Abrindo("p"),
            "aguardando_leitura" => IngestionQueryFactory.AguardandoLeitura("p"),
            "lendo" => IngestionQueryFactory.AguardandoLeitura("p") with { Estado = "lendo" },
            _ => IngestionQueryFactory.Recusado("p", "tempo_esgotado"),
        };

        Assert.Equal(expected, DocumentStateMachine.FromModule(query));
    }

    [Fact]
    public void Given_pronto_with_one_page_read_When_mapping_Then_aguardando_conferencia()
    {
        var query = IngestionQueryFactory.ProntoPages("p", null, [IngestionQueryFactory.Aceitar(1, "hemoglobina", 13.2m)]);

        Assert.Equal(DocumentStatus.AguardandoConferencia, DocumentStateMachine.FromModule(query));
    }

    [Fact]
    public void Given_pronto_with_all_pages_failed_When_mapping_Then_sem_leitura_automatica()
    {
        var query = IngestionQueryFactory.ProntoPages("p", null, null);

        Assert.Equal(DocumentStatus.SemLeituraAutomatica, DocumentStateMachine.FromModule(query));
    }

    public static TheoryData<DocumentStatus, DocumentStatus, bool> Moves => new()
    {
        { DocumentStatus.Recebido, DocumentStatus.Lendo, true },
        { DocumentStatus.Lendo, DocumentStatus.Limpando, false },
        { DocumentStatus.Limpando, DocumentStatus.Recusado, true },
        { DocumentStatus.Lendo, DocumentStatus.Recusado, true },
        { DocumentStatus.AguardandoConferencia, DocumentStatus.Recusado, false },
        { DocumentStatus.Recusado, DocumentStatus.Lendo, false },
        { DocumentStatus.Conferido, DocumentStatus.AguardandoConferencia, false },
        { DocumentStatus.Lendo, DocumentStatus.IndisponivelNoMotor, true },
        { DocumentStatus.IndisponivelNoMotor, DocumentStatus.Lendo, false },
        { DocumentStatus.AguardandoConferencia, DocumentStatus.Descartado, true },
        { DocumentStatus.SemLeituraAutomatica, DocumentStatus.Descartado, true },
        { DocumentStatus.Conferido, DocumentStatus.Descartado, false },
        { DocumentStatus.Descartado, DocumentStatus.Lendo, false },
    };

    [Theory]
    [MemberData(nameof(Moves))]
    public void Given_transition_When_checking_Then_only_forward_and_finals_never_leave(DocumentStatus from, DocumentStatus to, bool allowed)
    {
        Assert.Equal(allowed, DocumentStateMachine.CanMove(from, to));
    }
}
