using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Modules.Access.Contracts;

namespace Sanduleak.Core.Modules.Documents;

public static class DocumentsEndpoints
{
    public static RouteGroupBuilder MapDocuments(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        api.MapPost("/children/{childId:guid}/documents", Enviar.EnviarDocumento.Handle)
            .RequireChild(ChildAction.EnviarDocumento, ChildTransaction.AfterSlowCall)
            .Accepts<Stream>("application/pdf")
            // O Kestrel corta em 30 MB por padrão; o teto do envio é 50 MB (7.2).
            .WithMetadata(new Microsoft.AspNetCore.Mvc.RequestSizeLimitAttribute(Enviar.EnviarDocumento.MaxBytes))
            .DisableAntiforgery()
            .WithTags("Documentos");
        api.MapGet("/documents/{documentId:guid}", Consultar.ConsultarDocumento.Handle)
            .RequireChild(ChildAction.ResumoECartao).WithTags("Documentos");
        api.MapGet("/documents/{documentId:guid}/pages/{n:int:range(1,100)}", Paginas.PaginaDoDocumento.Handle)
            .RequireChild(ChildAction.CopiaLimpa).WithTags("Documentos");
        api.MapPost("/documents/{documentId:guid}/manual", Manual.RegistrarManual.Handle)
            .RequireChild(ChildAction.EnviarDocumento).WithTags("Documentos");
        api.MapPost("/documents/{documentId:guid}/validate", Validar.ValidarDocumento.Handle)
            .RequireChild(ChildAction.CurvasDeExame).WithTags("Documentos");
        api.MapPost("/documents/{documentId:guid}/discard", Descartar.DescartarDocumento.Handle)
            .RequireChild(ChildAction.DescartarDocumento).WithTags("Documentos");
        return api;
    }
}
