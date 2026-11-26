using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Modules.Access.Contracts;

namespace Sanduleak.Core.Modules.Children;

public static class ChildrenEndpoints
{
    public static RouteGroupBuilder MapChildren(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        // Formulário com arquivo: a proteção contra CSRF é o cookie SameSite=Strict mais o Origin obrigatório.
        api.MapPost("/children", CriarHistorico.CriarHistorico.Handle).RequireUserTransaction().DisableAntiforgery()
            .WithTags("Crianças");
        api.MapGet("/me/children", MinhasCriancas.MinhasCriancas.Handle).RequireUserTransaction().WithTags("Crianças");
        api.MapPost("/children/{childId:guid}/guardians", SegundoResponsavel.SegundoResponsavel.Handle)
            .RequireChild(ChildAction.ConcederERevogar).DisableAntiforgery().WithTags("Crianças");
        api.MapGet("/children/{childId:guid}/about", SobreACrianca.SobreACrianca.Get)
            .RequireChild(ChildAction.ResumoECartao).WithTags("Crianças");
        api.MapPost("/children/{childId:guid}/about", SobreACrianca.SobreACrianca.Post)
            .RequireChild(ChildAction.EditarSobreACrianca).WithTags("Crianças");
        return api;
    }
}
