using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Review;

/// <summary>A conexão do papel sanduleak_review (ConnectionStrings:Review): só enxerga review.*, o vínculo e o selo.</summary>
public sealed class ReviewDatabase(string connection)
{
    public AppDbContext Create() => new(DataSetup.Options(connection, new FixedCurrentUser(null)));
}

public static class ReviewEndpoints
{
    public static RouteGroupBuilder MapReview(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        var review = api.MapGroup("/review").WithTags("Fila do time");
        review.MapGet("/queue", Fila.FilaDoTime.List).RequireRevisor();
        review.MapGet("/{itemId:guid}/evidence", Fila.FilaDoTime.Evidence).RequireRevisor();
        review.MapPost("/{itemId:guid}/decision", Decidir.DecidirItem.Handle).RequireRevisor();
        return api;
    }

    /// <summary>Só conta de revisor; qualquer outra pessoa recebe 404, como rota que não existe.</summary>
    public static RouteHandlerBuilder RequireRevisor(this RouteHandlerBuilder builder) =>
        builder.RequireAuthorization().AddEndpointFilter(async (ctx, next) =>
            ctx.HttpContext.User.GetKind() == UserKind.Revisor ? await next(ctx) : Problems.NotFound());
}
