using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Modules.Access.Contracts;

namespace Sanduleak.Core.Modules.Exams;

public static class ExamsEndpoints
{
    public static RouteGroupBuilder MapExams(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        api.MapGet("/documents/{documentId:guid}/readings", Leituras.LeiturasDoDocumento.Handle)
            .RequireChild(ChildAction.LeiturasDoDocumento).WithTags("Exames");
        api.MapPost("/readings/{readingId:guid}/decision", Decidir.DecidirLeitura.Handle)
            .RequireChild(ChildAction.ConfirmarLeitura).WithTags("Exames");
        api.MapPost("/documents/{documentId:guid}/pages/{n:int:range(1,100)}/confirm", ConfirmarPagina.ConfirmarPagina.Handle)
            .RequireChild(ChildAction.ConfirmarLeitura).WithTags("Exames");
        api.MapGet("/children/{childId:guid}/exams", Exames.ExamesDaCrianca.Handle)
            .RequireChild(ChildAction.CurvasDeExame).WithTags("Exames");
        api.MapGet("/children/{childId:guid}/exams/{code}/series", Serie.SerieDoExame.Handle)
            .RequireChild(ChildAction.CurvasDeExame).WithTags("Exames");
        api.MapGet("/children/{childId:guid}/exams/series", Serie.SeriesDoExame.Handle)
            .RequireChild(ChildAction.CurvasDeExame).WithTags("Exames");
        return api;
    }
}
