using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.AncoraDiaria;
using Sanduleak.Core.Modules.Documents;
using Sanduleak.Core.Modules.Documents.Acompanhar;
using Sanduleak.Core.Modules.Identity;
using Sanduleak.Core.Modules.Ingestion;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Modules.Notifications;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Worker;

var builder = Host.CreateApplicationBuilder(args);
var config = builder.Configuration;
var services = builder.Services;

// O Worker usa o papel sanduleak_worker, sem pessoa no contexto (app.user_id vazio).
var workerConnection = config.GetConnectionString("Worker")
    ?? throw new InvalidOperationException("ConnectionStrings:Worker não definida");
AppDbContext CreateContext() => new(DataSetup.Options(workerConnection, new FixedCurrentUser(null)));

services.AddSingleton(TimeProvider.System);
services.AddSingleton<Func<AppDbContext>>(CreateContext);
services.AddSingleton<INotificationSender>(sp => new FileNotificationSender(
    config["Avisos:Pasta"] ?? Path.Combine("deploy", "caixa-de-saida"), sp.GetRequiredService<TimeProvider>()));
services.AddSingleton<IContactDirectory>(new ContactDirectory(CreateContext));
services.AddSingleton<OutboxDispatcher>();
services.AddHostedService<NotificationDispatchService>();

// Cliente do módulo de ingestão: endereço e código só de variável de ambiente (Ingestao__Url, Ingestao__Codigo).
services.AddHttpClient<IIngestionClient, IngestionClient>(http =>
{
    http.BaseAddress = new Uri((config["Ingestao:Url"] ?? throw new InvalidOperationException("Ingestao:Url não definida")).TrimEnd('/') + "/");
    http.DefaultRequestHeaders.Authorization = new("Bearer",
        config["Ingestao:Codigo"] ?? throw new InvalidOperationException("Ingestao:Codigo não definido"));
    http.Timeout = TimeSpan.FromMinutes(1);
}).ConfigurePrimaryHttpMessageHandler(() => new SocketsHttpHandler { AllowAutoRedirect = false });
services.AddSingleton(sp => new IngestionPoller(CreateContext, sp.GetRequiredService<IIngestionClient>(), sp.GetRequiredService<TimeProvider>()));
services.AddHostedService<IngestionPollingService>();
services.AddSingleton(sp => new RevokedAuthors(CreateContext, sp.GetRequiredService<TimeProvider>()));
services.AddHostedService<RevokedAuthorsService>();
var auditReaderConnection = config.GetConnectionString("AuditReader")
    ?? throw new InvalidOperationException("ConnectionStrings:AuditReader não definida");
services.AddSingleton(sp => new DailyAudit(auditReaderConnection, CreateContext,
    new LocalTimestampAuthority(sp.GetRequiredService<TimeProvider>()), sp.GetRequiredService<TimeProvider>()));
services.AddHostedService<AuditVerificationService>();

var host = builder.Build();
await host.RunAsync();
