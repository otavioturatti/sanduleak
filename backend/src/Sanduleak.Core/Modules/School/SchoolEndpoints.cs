using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Modules.Access.Contracts;

namespace Sanduleak.Core.Modules.School;

public static class SchoolEndpoints
{
    public static RouteGroupBuilder MapSchool(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        api.MapGet("/children/{childId:guid}/school", VisaoEssencial.VisaoEssencial.Handle)
            .RequireChild(ChildAction.VisaoDaEscola).WithTags("Escola");
        api.MapPost("/children/{childId:guid}/observations", Observacoes.EscreverObservacao.Handle)
            .RequireChild(ChildAction.EscreverObservacao).WithTags("Escola");
        return api;
    }
}
