using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Modules.Access.Contracts;

namespace Sanduleak.Core.Modules.Timeline;

public static class TimelineEndpoints
{
    public static RouteGroupBuilder MapTimeline(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        api.MapGet("/children/{childId:guid}/timeline", Registros.LinhaDoTempo.Handle)
            .RequireChild(ChildAction.ResumoDosRelatorios).WithTags("Linha do tempo");
        return api;
    }
}
