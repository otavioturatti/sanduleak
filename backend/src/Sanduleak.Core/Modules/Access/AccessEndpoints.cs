using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Modules.Access.Contracts;

namespace Sanduleak.Core.Modules.Access;

public static class AccessEndpoints
{
    /// <summary>A mesma política de limite do login (configurada na API).</summary>
    public const string LoginRateLimit = "login";

    public static RouteGroupBuilder MapAccess(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        var grants = api.MapGroup("/children/{childId:guid}/grants").WithTags("Acessos");
        grants.MapGet("", Concessoes.Concessoes.List).RequireChild(ChildAction.ConcederERevogar);
        grants.MapPost("", Concessoes.Concessoes.Create).RequireChild(ChildAction.ConcederERevogar);
        grants.MapPatch("/{grantId:guid}", Concessoes.Concessoes.ChangeLevel).RequireChild(ChildAction.ConcederERevogar);
        grants.MapDelete("/{grantId:guid}", Concessoes.Concessoes.Revoke).RequireChild(ChildAction.ConcederERevogar);
        api.MapPost("/children/{childId:guid}/invites", Convites.Convites.Create)
            .RequireChild(ChildAction.ConcederERevogar).WithTags("Acessos");
        api.MapPost("/invites/{token}/accept", Convites.Convites.Accept)
            .AllowAnonymous().RequireRateLimiting(LoginRateLimit).WithTags("Acessos");
        api.MapPost("/children/{childId:guid}/visit-links", LinkDeVisita.LinkDeVisita.Create)
            .RequireChild(ChildAction.ConcederERevogar).WithTags("Acessos");
        api.MapDelete("/children/{childId:guid}/visit-links", LinkDeVisita.LinkDeVisita.Cancel)
            .RequireChild(ChildAction.ConcederERevogar).WithTags("Acessos");
        api.MapPost("/documents/{documentId:guid}/release", LiberarDocumento.LiberarDocumento.Handle)
            .RequireChild(ChildAction.ConcederERevogar).WithTags("Acessos");
        api.MapPost("/visit-links/{token}/open", LinkDeVisita.LinkDeVisita.Open)
            .AllowAnonymous().RequireRateLimiting(LoginRateLimit).WithTags("Acessos");
        return api;
    }
}
