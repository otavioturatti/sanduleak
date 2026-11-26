using Sanduleak.Core.Shared;

namespace Sanduleak.Api.Seguranca;

/// <summary>
/// Anti-CSRF: além do cookie SameSite=Strict, todo método que muda dado exige Origin igual à origem da API.
/// </summary>
public sealed class OriginCheckMiddleware(RequestDelegate next, IConfiguration config)
{
    private readonly string _origem = (config["App:Origem"] ?? throw new InvalidOperationException("App:Origem não definida"))
        .TrimEnd('/');

    public async Task InvokeAsync(HttpContext http)
    {
        var method = http.Request.Method;
        var muda = HttpMethods.IsPost(method) || HttpMethods.IsPut(method) || HttpMethods.IsPatch(method) || HttpMethods.IsDelete(method);
        if (muda && !string.Equals(http.Request.Headers.Origin.ToString().TrimEnd('/'), _origem, StringComparison.OrdinalIgnoreCase))
        {
            await Problems.Of(StatusCodes.Status403Forbidden, "origem_invalida", "Origem do pedido não permitida.").ExecuteAsync(http);
            return;
        }

        await next(http);
    }
}
