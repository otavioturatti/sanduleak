using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;

namespace Sanduleak.Core.Modules.Downloads;

/// <summary>Downloads (v3, rotas com *): filtro de criança, depois código do dia. O original nunca sai; não há rota para ele.</summary>
public static class DownloadsEndpoints
{
    public static RouteGroupBuilder MapDownloads(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        api.MapGet("/documents/{documentId:guid}/download", CopiaLimpa.BaixarCopiaLimpa.Handle)
            .RequireChild(ChildAction.Baixar, ChildTransaction.AfterSlowCall).RequireStrongAuth().WithTags("Downloads");
        api.MapGet("/children/{childId:guid}/downloads/timeline.pdf", LinhaDoTempoPdf.BaixarLinhaDoTempo.Handle)
            .RequireChild(ChildAction.Baixar).RequireStrongAuth().WithTags("Downloads");
        return api;
    }
}
