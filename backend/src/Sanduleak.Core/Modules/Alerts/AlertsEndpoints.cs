using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Modules.Access.Contracts;

namespace Sanduleak.Core.Modules.Alerts;

public static class AlertsEndpoints
{
    public static RouteGroupBuilder MapAlerts(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        api.MapGet("/children/{childId:guid}/alerts", Alertas.List).RequireChild(ChildAction.LerAlertas).WithTags("Alertas");
        api.MapPost("/children/{childId:guid}/alerts", Alertas.Create).RequireChild(ChildAction.EscreverAlerta).WithTags("Alertas");
        api.MapPost("/alerts/{alertId:guid}/ack", Alertas.Ack).RequireChild(ChildAction.LerAlertas).WithTags("Alertas");
        api.MapPost("/alerts/{alertId:guid}/close", Alertas.Close).RequireChild(ChildAction.EscreverAlerta).WithTags("Alertas");
        return api;
    }
}
