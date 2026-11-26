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
        auth.MapPost("/channel", TrocarCanal.TrocarCanal.Handle).RequireUserTransaction();
        auth.MapPost("/logout", Sair.Sair.Handle).RequireAuthorization();
        api.MapGet("/me/personal-code", CodigoPessoal.CodigoPessoal.Handle).RequireUserTransaction().WithTags("Login");
        return api;
    }
}
