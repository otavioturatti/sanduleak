using System.Threading.RateLimiting;
using Microsoft.AspNetCore.Authentication;
using Sanduleak.Api.Seguranca;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access;
using Sanduleak.Core.Modules.Alerts;
using Sanduleak.Core.Modules.Audit.Consultar;
using Sanduleak.Core.Modules.Downloads;
using Sanduleak.Core.Composition;
using Sanduleak.Core.Modules.Children;
using Sanduleak.Core.Modules.Documents;
using Sanduleak.Core.Modules.Exams;
using Sanduleak.Core.Modules.School;
using Sanduleak.Core.Modules.Timeline;
using Sanduleak.Core.Modules.Identity;
using Sanduleak.Core.Modules.Ingestion;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Notifications;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Modules.Review;
using Sanduleak.Core.Shared;

var builder = WebApplication.CreateBuilder(args);

// Comando de linha: "migrar" aplica as migrações com o papel dono (ConnectionStrings:Owner) e sai.
if (args.Length > 0 && args[0] == "migrar")
{
    var owner = builder.Configuration.GetConnectionString("Owner")
        ?? throw new InvalidOperationException("ConnectionStrings:Owner não definida");
    await Migrator.MigrateAsync(owner, CancellationToken.None);
    return;
}

// Comando de linha: "criar-revisor <email> <celular>" cria a conta de revisor do time (nunca por rota). A pessoa entra
// depois pelo login normal (link e código do aparelho) e usa /review.
if (args.Length == 3 && args[0] == "criar-revisor")
{
    var appConnection = builder.Configuration.GetConnectionString("App")
        ?? throw new InvalidOperationException("ConnectionStrings:App não definida");
    var created = await RevisorAccounts.CreateAsync(appConnection, args[1], args[2], CancellationToken.None);
    Console.WriteLine(created ? "Revisor criado." : "E-mail ou celular fora do formato, ou e-mail já usado.");
    return;
}

builder.WebHost.ConfigureKestrel(o => o.AddServerHeader = false);
var config = builder.Configuration;
var services = builder.Services;
services.AddProblemDetails();
services.AddOpenApi();
services.AddHttpContextAccessor();
services.AddSingleton(TimeProvider.System);
services.AddScoped<ICurrentUser, HttpCurrentUser>();
services.AddSanduleakData(config.GetConnectionString("App")
    ?? throw new InvalidOperationException("ConnectionStrings:App não definida"));
services.AddSanduleakCore();
services.AddSingleton(new ReviewDatabase(config.GetConnectionString("Review")
    ?? throw new InvalidOperationException("ConnectionStrings:Review não definida")));
services.AddSingleton<IObjectStorage>(new S3ObjectStorage(
    config["S3:Endpoint"] ?? throw new InvalidOperationException("S3:Endpoint não definido"),
    config["S3:AccessKey"] ?? throw new InvalidOperationException("S3:AccessKey não definido"),
    config["S3:SecretKey"] ?? throw new InvalidOperationException("S3:SecretKey não definido")));
// Cliente do módulo de ingestão: endereço e código só de variável de ambiente (Ingestao__Url, Ingestao__Codigo).
services.AddHttpClient<IIngestionClient, IngestionClient>(http =>
{
    http.BaseAddress = new Uri((config["Ingestao:Url"] ?? throw new InvalidOperationException("Ingestao:Url não definida")).TrimEnd('/') + "/");
    http.DefaultRequestHeaders.Authorization = new("Bearer",
        config["Ingestao:Codigo"] ?? throw new InvalidOperationException("Ingestao:Codigo não definido"));
    http.Timeout = TimeSpan.FromMinutes(3);
}).ConfigurePrimaryHttpMessageHandler(() => new SocketsHttpHandler { AllowAutoRedirect = false });
services.AddSingleton<ICatalogCache>(sp => new CatalogCache(
    () => sp.CreateScope().ServiceProvider.GetRequiredService<IIngestionClient>(), sp.GetRequiredService<TimeProvider>()));
services.AddSingleton<INotificationSender>(sp => new FileNotificationSender(
    config["Avisos:Pasta"] ?? Path.Combine("deploy", "caixa-de-saida"), sp.GetRequiredService<TimeProvider>()));

services.AddAuthentication(SessionClaims.Scheme)
    .AddScheme<AuthenticationSchemeOptions, SessionAuthHandler>(SessionClaims.Scheme, null);
services.AddAuthorization();

var pedidosDeLogin = config.GetValue("Limites:PedidosDeLoginPorMinuto", 5);
services.AddRateLimiter(o =>
{
    o.RejectionStatusCode = StatusCodes.Status429TooManyRequests;
    o.AddPolicy(IdentityEndpoints.LoginRateLimit, http => RateLimitPartition.GetFixedWindowLimiter(
        http.Connection.RemoteIpAddress?.ToString() ?? "desconhecido",
        _ => new FixedWindowRateLimiterOptions { PermitLimit = pedidosDeLogin, Window = TimeSpan.FromMinutes(1) }));
});

var app = builder.Build();

// Cookie sem Secure só existe fora de produção (compose local para o Postman).
if (app.Environment.IsProduction() && !SessionClaims.SecureCookie(config))
{
    throw new InvalidOperationException("Sessao:CookieSeguro=false não é permitido em produção");
}

app.UseExceptionHandler();
app.UseStatusCodePages();
app.UseMiddleware<OriginCheckMiddleware>();
app.UseRateLimiter();
app.UseAuthentication();
app.UseAuthorization();

// Contrato para o front (tipos gerados em TypeScript). Só fora de produção.
if (!app.Environment.IsProduction())
{
    app.MapOpenApi();
}

var api = app.MapGroup("/api/v1");
api.MapIdentity();
api.MapAccess();
api.MapChildren();
api.MapDocuments();
api.MapExams();
api.MapTimeline();
api.MapAlerts();
api.MapSchool();
api.MapAudit();
api.MapReview();
api.MapDownloads();

await app.RunAsync();

public partial class Program;
