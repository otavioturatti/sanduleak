using Sanduleak.Core.Modules.Access.Contracts;

namespace Sanduleak.Core.Modules.Access.Policy;

/// <summary>
/// A matriz da v3 (seção 8), com as regras do desenho: escola nunca vê exame (D79), visitante só os próprios
/// registros na linha do tempo (mapa de navegação, Fluxo 4), quem confirma é quem enviou (P26 em aberto).
/// LeiturasDoDocumento não está na v3: é CurvasDeExame mais "só os próprios" para quem confirma sem ver as curvas
/// (essencial e revogado), porque quem confirma precisa ver o que confirma.
/// Conferida célula a célula por teste (D68, regra 5).
/// </summary>
public static class PermissionMatrix
{
    private const Permission N = Permission.Nao;
    private const Permission S = Permission.Sim;
    private const Permission P = Permission.SoProprios;
    private const Permission L = Permission.ProprioOuLiberado;

    // Colunas: Responsavel, ProfissionalTudo, ProfissionalEssencial, Escola, Visitante, Revogado.
    private static readonly Dictionary<ChildAction, Permission[]> Table = new()
    {
        [ChildAction.ResumoECartao] = [S, S, S, S, S, N],
        [ChildAction.CurvasDeExame] = [S, S, N, N, S, N],
        [ChildAction.ResumoDosRelatorios] = [S, S, P, P, P, P],
        [ChildAction.CopiaLimpa] = [S, L, P, N, P, P],
        [ChildAction.EnviarDocumento] = [S, S, S, N, S, N],
        [ChildAction.ConfirmarLeitura] = [P, P, P, N, P, P],
        [ChildAction.LeiturasDoDocumento] = [S, S, P, N, S, P],
        [ChildAction.EscreverAlerta] = [S, S, S, S, N, N],
        [ChildAction.LerAlertas] = [S, P, P, P, S, N],
        [ChildAction.ConcederERevogar] = [S, N, N, N, N, N],
        [ChildAction.Baixar] = [S, P, P, N, N, P],
        [ChildAction.RegistroDeAcessos] = [S, P, P, P, N, N],
        [ChildAction.VisaoDaEscola] = [S, N, N, S, N, N],
        [ChildAction.EscreverObservacao] = [N, N, N, S, N, N],
        [ChildAction.EditarSobreACrianca] = [S, N, N, N, N, N],
        // A família descarta qualquer documento não confirmado (até o enviado por outro, por engano); o resto só o próprio.
        [ChildAction.DescartarDocumento] = [S, P, P, N, P, P],
    };

    public static Permission For(AccessProfile profile, ChildAction action) => Table[action][(int)profile];
}
