using System.Security.Claims;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity.Contracts;

public enum UserKind
{
    Responsavel,
    Profissional,
    Escola,
    Instrutor,
    Visitante,
    Revisor,
}

public static class UserKinds
{
    public static string Code(UserKind kind) => kind.ToString().ToLowerInvariant();

    public static UserKind Parse(string code) => Enum.Parse<UserKind>(code, ignoreCase: true);
}

/// <summary>Código do dia (v3, seção 7): a confirmação forte vale até o fim do dia civil em Brasília (UTC-3 fixo).</summary>
public static class StrongAuth
{
    private static readonly TimeSpan Brasilia = TimeSpan.FromHours(-3);

    public static bool IsToday(DateTimeOffset? confirmedAt, DateTimeOffset now) =>
        confirmedAt is { } at && at.ToOffset(Brasilia).Date == now.ToOffset(Brasilia).Date;
}

public static class SessionClaims
{
    /// <summary>
    /// Secure no cookie: verdadeiro por padrão e sempre em produção. Só o compose de desenvolvimento desliga
    /// (Sessao__CookieSeguro=false), para ferramentas como o Postman mandarem o cookie em http://localhost.
    /// </summary>
    public static bool SecureCookie(Microsoft.Extensions.Configuration.IConfiguration config) =>
        !string.Equals(config?["Sessao:CookieSeguro"], "false", StringComparison.OrdinalIgnoreCase);

    public const string Scheme = "Sessao";
    public const string CookieName = "sdlk_sessao";
    public const string UserIdType = "sub";
    public const string KindType = "kind";

    /// <summary>Hash da sessão atual (hex), para o filtro do código do dia ler a confirmação dela.</summary>
    public const string SessionHashType = "sid";

    public static UserId? GetUserId(this ClaimsPrincipal principal)
    {
        ArgumentNullException.ThrowIfNull(principal);
        var value = principal.FindFirstValue(UserIdType);
        return Guid.TryParse(value, out var id) ? new UserId(id) : null;
    }

    public static UserKind? GetKind(this ClaimsPrincipal principal)
    {
        ArgumentNullException.ThrowIfNull(principal);
        var value = principal.FindFirstValue(KindType);
        return value is null ? null : UserKinds.Parse(value);
    }
}

/// <summary>A pessoa dona de um código pessoal (profissional, escola ou instrutor), para a família conceder acesso.</summary>
public interface IPersonalCodeDirectory
{
    Task<(UserId User, UserKind Kind)?> FindAsync(string code, CancellationToken ct);
}

/// <summary>Conta e sessão para quem entra por convite ou link de visita (Access cria, Identity guarda).</summary>
public interface ISessionStarter
{
    /// <summary>A conta do e-mail com o tipo pedido; nula se o e-mail já é de uma conta de outro tipo.</summary>
    Task<UserId?> FindOrCreateAsync(string email, string phone, UserKind kind, string? name, CancellationToken ct);

    /// <summary>A conta que já usa este e-mail, ou nula.</summary>
    Task<UserId?> FindByEmailAsync(string email, CancellationToken ct);

    /// <summary>
    /// Abre a sessão no aparelho e o marca como confiável. Dispositivo compartilhado (D.. revisão): sessão bem mais
    /// curta, porque mais de uma pessoa usa o mesmo aparelho.
    /// </summary>
    Task StartAsync(Microsoft.AspNetCore.Http.HttpContext http, UserId user, string deviceId, bool dispositivoCompartilhado, CancellationToken ct);
}
