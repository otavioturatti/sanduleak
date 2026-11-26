using Microsoft.AspNetCore.Http;

namespace Sanduleak.Core.Shared;

/// <summary>Erros em application/problem+json com código estável no <c>type</c>.</summary>
public static class Problems
{
    public const string TypeBase = "https://sanduleak.local/erros/";

    public static IResult Of(int status, string code, string title) =>
        Results.Problem(type: TypeBase + code, title: title, statusCode: status);

    public static IResult NotFound() => Of(StatusCodes.Status404NotFound, "nao_encontrado", "Não encontrado.");
}
