using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Access.Contracts;

/// <summary>As ações sobre uma criança, linhas da matriz de permissões (v3, seção 8).</summary>
public enum ChildAction
{
    ResumoECartao,
    CurvasDeExame,
    ResumoDosRelatorios,
    CopiaLimpa,
    EnviarDocumento,
    ConfirmarLeitura,

    /// <summary>
    /// As leituras de um documento, para conferir. Não está na v3: quem confirma precisa ver o que confirma, mesmo sem
    /// as curvas (achado R2-2).
    /// </summary>
    LeiturasDoDocumento,
    EscreverAlerta,
    LerAlertas,
    ConcederERevogar,
    Baixar,
    RegistroDeAcessos,
    VisaoDaEscola,
    EscreverObservacao,
    EditarSobreACrianca,
    DescartarDocumento,
}

public enum AccessProfile
{
    Responsavel,
    ProfissionalTudo,
    ProfissionalEssencial,
    Escola,
    Visitante,
    Revogado,
}

/// <summary>Sim; não; só o que a pessoa enviou; ou o que enviou mais o que a família liberou (D23).</summary>
public enum Permission
{
    Nao,
    Sim,
    SoProprios,
    ProprioOuLiberado,
}

public sealed record AccessDecision(AccessProfile? Profile, Permission Permission)
{
    public static readonly AccessDecision Denied = new(null, Permission.Nao);

    public bool Allowed => Permission != Permission.Nao;
}

/// <summary>O ponto único que decide, negando por padrão (D68, barreira 1).</summary>
public interface IAccessPolicy
{
    Task<AccessDecision> DecideAsync(UserId user, ChildId child, ChildAction action, CancellationToken ct);
}

/// <summary>A criança dona do recurso da rota (o id na URL é só um pedido).</summary>
public interface IChildResolver
{
    Task<ChildId?> ResolveAsync(RouteValueDictionary route, CancellationToken ct);
}

public static class ChildActions
{
    /// <summary>Nome da ação no registro de acessos, em snake_case.</summary>
    public static string Code(ChildAction action) =>
        "crianca." + string.Concat(action.ToString().Select((c, i) => i > 0 && char.IsUpper(c) ? "_" + char.ToLowerInvariant(c) : char.ToLowerInvariant(c).ToString()));
}

/// <summary>A regra do perfil, num lugar só: a política e as listas usam a mesma.</summary>
public static class AccessProfiles
{
    /// <param name="guardianApproved">responsável ativo com vínculo aprovado (D67).</param>
    /// <param name="userKind">tipo da conta (escola e instrutor são sempre Escola, D79).</param>
    /// <param name="activeLevel">nível da concessão ativa, ou nulo.</param>
    /// <param name="activeKind">tipo da concessão ativa (convite ou visita), ou nulo.</param>
    /// <param name="anyGrant">já teve alguma concessão (revogada ou vencida conta como Revogado).</param>
    public static AccessProfile? From(bool guardianApproved, string? userKind, string? activeLevel, string? activeKind, bool anyGrant)
    {
        if (guardianApproved)
        {
            return AccessProfile.Responsavel;
        }

        if (activeLevel is not null)
        {
            return userKind switch
            {
                "escola" or "instrutor" => AccessProfile.Escola,
                "visitante" => AccessProfile.Visitante,
                _ when activeKind == "visita" => AccessProfile.Visitante,
                _ => activeLevel == "tudo" ? AccessProfile.ProfissionalTudo : AccessProfile.ProfissionalEssencial,
            };
        }

        return anyGrant ? AccessProfile.Revogado : null;
    }

    public static string Code(AccessProfile profile) => profile switch
    {
        AccessProfile.Responsavel => "responsavel",
        AccessProfile.ProfissionalTudo => "profissional_tudo",
        AccessProfile.ProfissionalEssencial => "profissional_essencial",
        AccessProfile.Escola => "escola",
        AccessProfile.Visitante => "visitante",
        _ => "revogado",
    };
}
