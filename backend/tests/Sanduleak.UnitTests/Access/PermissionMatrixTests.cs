using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Access.Policy;

namespace Sanduleak.UnitTests.Access;

public sealed class PermissionMatrixTests
{
    // A tabela do desenho (Plano 1, Tarefa 6), coluna por perfil:
    // Responsavel, ProfissionalTudo, ProfissionalEssencial, Escola, Visitante, Revogado.
    private static readonly Dictionary<ChildAction, string[]> Expected = new()
    {
        [ChildAction.ResumoECartao] = ["Sim", "Sim", "Sim", "Sim", "Sim", "Nao"],
        [ChildAction.CurvasDeExame] = ["Sim", "Sim", "Nao", "Nao", "Sim", "Nao"],
        [ChildAction.ResumoDosRelatorios] = ["Sim", "Sim", "SoProprios", "SoProprios", "SoProprios", "SoProprios"],
        [ChildAction.CopiaLimpa] = ["Sim", "ProprioOuLiberado", "SoProprios", "Nao", "SoProprios", "SoProprios"],
        [ChildAction.EnviarDocumento] = ["Sim", "Sim", "Sim", "Nao", "Sim", "Nao"],
        [ChildAction.ConfirmarLeitura] = ["SoProprios", "SoProprios", "SoProprios", "Nao", "SoProprios", "SoProprios"],
        [ChildAction.LeiturasDoDocumento] = ["Sim", "Sim", "SoProprios", "Nao", "Sim", "SoProprios"],
        [ChildAction.EscreverAlerta] = ["Sim", "Sim", "Sim", "Sim", "Nao", "Nao"],
        [ChildAction.LerAlertas] = ["Sim", "SoProprios", "SoProprios", "SoProprios", "Sim", "Nao"],
        [ChildAction.ConcederERevogar] = ["Sim", "Nao", "Nao", "Nao", "Nao", "Nao"],
        [ChildAction.Baixar] = ["Sim", "SoProprios", "SoProprios", "Nao", "Nao", "SoProprios"],
        [ChildAction.RegistroDeAcessos] = ["Sim", "SoProprios", "SoProprios", "SoProprios", "Nao", "Nao"],
        [ChildAction.VisaoDaEscola] = ["Sim", "Nao", "Nao", "Sim", "Nao", "Nao"],
        [ChildAction.EscreverObservacao] = ["Nao", "Nao", "Nao", "Sim", "Nao", "Nao"],
        [ChildAction.EditarSobreACrianca] = ["Sim", "Nao", "Nao", "Nao", "Nao", "Nao"],
        [ChildAction.DescartarDocumento] = ["Sim", "SoProprios", "SoProprios", "Nao", "SoProprios", "SoProprios"],
    };

    private static readonly AccessProfile[] Profiles =
    [
        AccessProfile.Responsavel, AccessProfile.ProfissionalTudo, AccessProfile.ProfissionalEssencial,
        AccessProfile.Escola, AccessProfile.Visitante, AccessProfile.Revogado,
    ];

    public static TheoryData<ChildAction, AccessProfile, Permission> Cells()
    {
        var data = new TheoryData<ChildAction, AccessProfile, Permission>();
        foreach (var (action, row) in Expected)
        {
            for (var i = 0; i < Profiles.Length; i++)
            {
                data.Add(action, Profiles[i], Enum.Parse<Permission>(row[i]));
            }
        }

        return data;
    }

    [Theory]
    [MemberData(nameof(Cells))]
    public void Given_matrix_When_reading_cell_Then_equals_table_of_design(ChildAction action, AccessProfile profile, Permission expected)
    {
        Assert.Equal(expected, PermissionMatrix.For(profile, action));
    }

    [Fact]
    public void Given_every_action_When_listing_table_Then_all_actions_are_covered()
    {
        Assert.Equal(Enum.GetValues<ChildAction>().ToHashSet(), Expected.Keys.ToHashSet());
    }
}
