using System.Security.Cryptography;
using DotNet.Testcontainers.Builders;
using Npgsql;
using Sanduleak.Core.Data;
using Sanduleak.Core.Shared;
using Testcontainers.PostgreSql;
using Xunit;

namespace Sanduleak.TestKit;

/// <summary>
/// PostgreSQL 17 real em contêiner, com os papéis do deploy/postgres/sql/01-papeis.sql e as migrações
/// aplicadas pelo papel dono. Senhas sorteadas a cada execução.
/// </summary>
public sealed class DatabaseFixture : IAsyncLifetime
{
    private const string Database = "sanduleak";
    private const string Admin = "sanduleak_admin";
    private readonly Dictionary<string, string> _passwords = new()
    {
        ["owner"] = Secret(),
        ["app"] = Secret(),
        ["worker"] = Secret(),
        ["review"] = Secret(),
        ["audit"] = Secret(),
    };

    private readonly string _adminPassword = Secret();

    private readonly PostgreSqlContainer _container;

    public DatabaseFixture()
    {
        _container = new PostgreSqlBuilder("postgres:17-alpine")
            .WithUsername(Admin)
            .WithPassword(_adminPassword)
            .WithDatabase(Database)
            .WithResourceMapping(
            System.IO.File.ReadAllBytes(RepoPaths.File("deploy", "postgres", "sql", "01-papeis.sql")),
            FilePath.Of("/sanduleak-sql/01-papeis.sql"))
            .Build();
    }

    /// <summary>Superusuário do contêiner: só para montar dado de teste por fora das políticas.</summary>
    public string AdminConnection => new NpgsqlConnectionStringBuilder(_container.GetConnectionString()) { Pooling = false }.ConnectionString;

    public string OwnerConnection => Role("sanduleak_owner", "owner");

    public string AppConnection => Role("sanduleak_app", "app");

    public string WorkerConnection => Role("sanduleak_worker", "worker");

    public string ReviewConnection => Role("sanduleak_review", "review");

    public string AuditReaderConnection => Role("sanduleak_audit_reader", "audit");

    public AppDbContext CreateAppContext(UserId? user) =>
        new(DataSetup.Options(AppConnection, new FixedCurrentUser(user)));

    public AppDbContext CreateWorkerContext() =>
        new(DataSetup.Options(WorkerConnection, new FixedCurrentUser(null)));

    public async Task InitializeAsync()
    {
        await _container.StartAsync();
        var result = await _container.ExecAsync(
        [
            "psql", "-v", "ON_ERROR_STOP=1", "-U", Admin, "-d", Database,
            "-v", $"banco={Database}",
            "-v", $"senha_owner={_passwords["owner"]}", "-v", $"senha_app={_passwords["app"]}",
            "-v", $"senha_worker={_passwords["worker"]}", "-v", $"senha_review={_passwords["review"]}",
            "-v", $"senha_audit={_passwords["audit"]}",
            "-f", "/sanduleak-sql/01-papeis.sql",
        ]);
        if (result.ExitCode != 0)
        {
            throw new InvalidOperationException($"papéis não criados: {result.Stderr}");
        }

        await Migrator.MigrateAsync(OwnerConnection, CancellationToken.None);
    }

    public Task DisposeAsync() => _container.DisposeAsync().AsTask();

    private string Role(string user, string key) => new NpgsqlConnectionStringBuilder(_container.GetConnectionString())
    {
        Username = user,
        Password = _passwords[key],
        Pooling = false,
    }.ConnectionString;

    private static string Secret() => Convert.ToHexString(RandomNumberGenerator.GetBytes(16));
}

/// <summary>Arquivos do repositório a partir da pasta onde está o Sanduleak.sln.</summary>
public static class RepoPaths
{
    public static string Root { get; } = FindRoot();

    public static string File(params string[] parts) => Path.Combine([Root, .. parts]);

    private static string FindRoot()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !System.IO.File.Exists(Path.Combine(dir.FullName, "Sanduleak.sln")))
        {
            dir = dir.Parent;
        }

        return dir?.FullName ?? throw new InvalidOperationException("Sanduleak.sln não encontrado");
    }
}
