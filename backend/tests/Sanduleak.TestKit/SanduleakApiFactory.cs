using System.Net;
using DotNet.Testcontainers.Builders;
using DotNet.Testcontainers.Containers;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Time.Testing;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Xunit;

namespace Sanduleak.TestKit;

/// <summary>
/// A API em memória contra um PostgreSQL real em contêiner, com relógio falso e avisos em memória.
/// Cada cliente sai com um IP de teste próprio (cabeçalho X-Teste-Ip), para o limite por IP não misturar testes.
/// </summary>
public sealed class SanduleakApiFactory : WebApplicationFactory<Program>, IAsyncLifetime
{
    public const string Origin = "https://localhost";
    public const string TestIpHeader = "X-Teste-Ip";

    public DatabaseFixture Database { get; } = new();

    private readonly string _s3Key = Guid.NewGuid().ToString("N");
    private readonly string _s3Secret = Guid.NewGuid().ToString("N");
    private IContainer? _s3;

    /// <summary>
    /// Relógio falso que começa na hora real. A API calcula prazos com ele, mas a RLS usa o now() do banco: parado numa
    /// data fixa, concessão com prazo (o link de visita de 24 horas) nascia vencida para o banco depois dessa data.
    /// Os testes só avançam o relógio, então ele nunca fica atrás do banco mais que a duração da suíte. Sem fração de
    /// segundo, porque o banco guarda microssegundos e há teste que compara a data gravada com a do relógio.
    /// </summary>
    public FakeTimeProvider Clock { get; } = new(StartOfRun());

    public InMemoryNotificationSender Notifications { get; } = new();

    public FakeIngestion Ingestion { get; } = new();

    public HttpClient CreateApiClient(string? origin = Origin, string? ip = null)
    {
        var client = CreateClient(new WebApplicationFactoryClientOptions
        {
            BaseAddress = new Uri("https://localhost"),
            AllowAutoRedirect = false,
            HandleCookies = true,
        });
        if (origin is not null)
        {
            client.DefaultRequestHeaders.Add("Origin", origin);
        }

        client.DefaultRequestHeaders.Add(TestIpHeader, ip ?? RandomIp());
        return client;
    }

    /// <summary>O token do último link de entrada mandado para o e-mail (lido do aviso em memória).</summary>
    public string LastLoginToken(string email)
    {
        var text = Notifications.LastTo(email).Text;
        return text[(text.IndexOf("#t=", StringComparison.Ordinal) + 3)..];
    }

    /// <summary>O token do convite (depois de "#c=") no último aviso ao contato.</summary>
    public string LastInviteToken(string contact)
    {
        var text = Notifications.LastTo(contact).Text;
        return text[(text.IndexOf("#c=", StringComparison.Ordinal) + 3)..];
    }

    /// <summary>O código de 6 dígitos do último aviso (SMS ou e-mail falso) ao contato.</summary>
    public string LastCode(string phone) => CodeIn(Notifications.LastTo(phone).Text);

    public static string CodeIn(string text) =>
        System.Text.RegularExpressions.Regex.Match(text, @"\b(\d{6})\b").Groups[1].Value;

    public async Task InitializeAsync()
    {
        // Armazenamento S3 real (SeaweedFS), com o mesmo script de subida do compose.
        _s3 = new ContainerBuilder("chrislusf/seaweedfs:4.55")
            .WithEntrypoint("/bin/sh", "/iniciar.sh")
            .WithResourceMapping(File.ReadAllBytes(RepoPaths.File("deploy", "seaweedfs", "iniciar.sh")), FilePath.Of("/iniciar.sh"))
            .WithEnvironment("S3_ACCESS_KEY", _s3Key)
            .WithEnvironment("S3_SECRET_KEY", _s3Secret)
            .WithPortBinding(8333, true)
            .WithWaitStrategy(Wait.ForUnixContainer().UntilHttpRequestIsSucceeded(r => r.ForPort(8333).ForStatusCode(HttpStatusCode.Forbidden)))
            .Build();
        await Task.WhenAll(Database.InitializeAsync(), _s3.StartAsync());
    }

    public string S3Endpoint => $"http://{_s3!.Hostname}:{_s3.GetMappedPublicPort(8333)}";

    async Task IAsyncLifetime.DisposeAsync()
    {
        await Database.DisposeAsync();
        if (_s3 is not null)
        {
            await _s3.DisposeAsync();
        }

        await base.DisposeAsync();
    }

    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        ArgumentNullException.ThrowIfNull(builder);
        builder.UseEnvironment("Testing");
        builder.UseSetting("ConnectionStrings:App", Database.AppConnection);
        builder.UseSetting("ConnectionStrings:Review", Database.ReviewConnection);
        builder.UseSetting("App:Origem", Origin);
        builder.UseSetting("App:ChaveDeIndice", "chave-de-indice-so-para-teste-0123456789");
        builder.UseSetting("S3:Endpoint", S3Endpoint);
        builder.UseSetting("S3:AccessKey", _s3Key);
        builder.UseSetting("S3:SecretKey", _s3Secret);
        builder.ConfigureTestServices(services =>
        {
            services.AddSingleton<TimeProvider>(Clock);
            services.AddSingleton<INotificationSender>(Notifications);
            services.AddSingleton<IIngestionClient>(Ingestion);
            services.AddSingleton<IStartupFilter, TestIpStartupFilter>();
        });
    }

    private static DateTimeOffset StartOfRun()
    {
        var now = TimeProvider.System.GetUtcNow();
        return new DateTimeOffset(now.Ticks - (now.Ticks % TimeSpan.TicksPerSecond), TimeSpan.Zero);
    }

    private static string RandomIp() =>
        $"10.{Random.Shared.Next(0, 255)}.{Random.Shared.Next(0, 255)}.{Random.Shared.Next(1, 255)}";

    private sealed class TestIpStartupFilter : IStartupFilter
    {
        public Action<IApplicationBuilder> Configure(Action<IApplicationBuilder> next) => app =>
        {
            app.Use(async (http, nextMiddleware) =>
            {
                if (IPAddress.TryParse(http.Request.Headers[TestIpHeader], out var ip))
                {
                    http.Connection.RemoteIpAddress = ip;
                }

                await nextMiddleware(http);
            });
            next(app);
        };
    }
}
