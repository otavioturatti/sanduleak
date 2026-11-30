using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Modules.Access.Contracts;

namespace Sanduleak.Core.Modules.Identity;

public static class IdentityEndpoints
{
    public const string LoginRateLimit = "login";

    public static RouteGroupBuilder MapIdentity(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        var auth = api.MapGroup("/auth").WithTags("Login");
        auth.MapPost("/link", PedirLink.PedirLink.Handle).AllowAnonymous().RequireRateLimiting(LoginRateLimit);
        auth.MapPost("/link/confirm", ConfirmarLink.ConfirmarLink.Handle).AllowAnonymous().RequireRateLimiting(LoginRateLimit);
        auth.MapPost("/device/confirm", ConfirmarAparelho.ConfirmarAparelho.Handle).AllowAnonymous().RequireRateLimiting(LoginRateLimit);
        auth.MapPost("/step-up", CodigoDoDia.CodigoDoDia.Handle).RequireAuthorization().RequireRateLimiting(LoginRateLimit);
        // A troca de canal abre a própria transação (o erro de código grava a tentativa) e manda código a um contato novo:
        // entra no limite por IP como os outros pedidos de código.
        auth.MapPost("/channel", TrocarCanal.TrocarCanal.Handle).RequireAuthorization().RequireRateLimiting(LoginRateLimit);
        auth.MapPost("/logout", Sair.Sair.Handle).RequireAuthorization();
        api.MapGet("/me", QuemSouEu.QuemSouEu.Handle).RequireUserTransaction().WithTags("Login");
        api.MapGet("/me/personal-code", CodigoPessoal.CodigoPessoal.Handle).RequireUserTransaction().WithTags("Login");
        return api;
    }
}
