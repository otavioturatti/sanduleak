using System.Security.Claims;
using System.Text.Encodings.Web;
using Microsoft.AspNetCore.Authentication;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Sanduleak.Core.Composition;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.TestKit;

/// <summary>
/// Uma API mínima, só de teste, com duas rotas atrás do filtro de criança: /eco (responde 200) e /falha (lança).
/// A pessoa vem do cabeçalho X-Usuario. Serve para provar o filtro sem depender das rotas do produto.
/// </summary>
public sealed class FilterHost : IAsyncDisposable
{
    private const string UserHeader = "X-Usuario";
    private readonly WebApplication _app;

    private FilterHost(WebApplication app) => _app = app;

    public static async Task<FilterHost> StartAsync(DatabaseFixture db)
    {
        ArgumentNullException.ThrowIfNull(db);
        var builder = WebApplication.CreateBuilder();
        builder.WebHost.UseTestServer();
        builder.Services.AddHttpContextAccessor();
        builder.Services.AddSingleton(TimeProvider.System);
        builder.Services.AddScoped<ICurrentUser>(sp =>
            new FixedCurrentUser(sp.GetRequiredService<IHttpContextAccessor>().HttpContext?.User.GetUserId()));
        builder.Services.AddSanduleakData(db.AppConnection);
        builder.Services.AddSanduleakCore();
        builder.Services.AddAuthentication("Teste").AddScheme<AuthenticationSchemeOptions, HeaderAuth>("Teste", null);
        builder.Services.AddAuthorization();

        var app = builder.Build();
        app.UseExceptionHandler(e => e.Run(http =>
        {
            http.Response.StatusCode = StatusCodes.Status500InternalServerError;
            return Task.CompletedTask;
        }));
        app.UseAuthentication();
        app.UseAuthorization();
        app.MapGet("/children/{childId}/eco", () => Results.Ok()).RequireChild(ChildAction.ResumoECartao);
        app.MapGet("/children/{childId}/falha", IResult () => throw new InvalidOperationException("falha de teste"))
            .RequireChild(ChildAction.ResumoECartao);
        app.MapGet("/children/{childId}/forte", () => Results.Ok()).RequireChild(ChildAction.Baixar).RequireStrongAuth();
        await app.StartAsync();
        return new FilterHost(app);
    }

    public HttpClient Client(UserId user)
    {
        var client = _app.GetTestClient();
        client.DefaultRequestHeaders.Add(UserHeader, user.ToString());
        return client;
    }

    /// <summary>Com a sessão (o segredo do cookie): o filtro do código do dia lê a sessão pelo hash.</summary>
    public HttpClient Client(UserId user, string session)
    {
        var client = Client(user);
        client.DefaultRequestHeaders.Add(SessionHeader, session);
        return client;
    }

    private const string SessionHeader = "X-Sessao";

    public async ValueTask DisposeAsync() => await _app.DisposeAsync();

    private sealed class HeaderAuth(IOptionsMonitor<AuthenticationSchemeOptions> o, ILoggerFactory l, UrlEncoder e)
        : AuthenticationHandler<AuthenticationSchemeOptions>(o, l, e)
    {
        protected override Task<AuthenticateResult> HandleAuthenticateAsync()
        {
            var id = Request.Headers[UserHeader].ToString();
            if (string.IsNullOrEmpty(id))
            {
                return Task.FromResult(AuthenticateResult.NoResult());
            }

            var claims = new List<Claim> { new(SessionClaims.UserIdType, id) };
            var session = Request.Headers[SessionHeader].ToString();
            if (!string.IsNullOrEmpty(session))
            {
                claims.Add(new Claim(SessionClaims.SessionHashType, Convert.ToHexString(Secrets.Hash(session))));
            }

            var identity = new ClaimsIdentity(claims, "Teste");
            return Task.FromResult(AuthenticateResult.Success(new AuthenticationTicket(new ClaimsPrincipal(identity), "Teste")));
        }
    }
}
