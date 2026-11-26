using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Design;
using Microsoft.Extensions.DependencyInjection;

namespace Sanduleak.Core.Data;

public static class DataSetup
{
    /// <summary>Opções do contexto: Npgsql, nomes em snake_case e o usuário passado ao banco.</summary>
    public static DbContextOptions<AppDbContext> Options(string connection, ICurrentUser user)
    {
        var builder = new DbContextOptionsBuilder<AppDbContext>();
        Configure(builder, connection, user);
        return builder.Options;
    }

    public static IServiceCollection AddSanduleakData(this IServiceCollection services, string connection)
    {
        services.AddDbContext<AppDbContext>((sp, b) => Configure(b, connection, sp.GetRequiredService<ICurrentUser>()));
        return services;
    }

    private static void Configure(DbContextOptionsBuilder builder, string connection, ICurrentUser user) =>
        builder.UseNpgsql(connection)
            .UseSnakeCaseNamingConvention()
            .AddInterceptors(new UserContextInterceptor(user));
}

/// <summary>Aplica as migrações com o papel dono das tabelas. Só o comando "migrar" e os testes usam.</summary>
public static class Migrator
{
    public static async Task MigrateAsync(string ownerConnection, CancellationToken ct)
    {
        await using var ctx = new AppDbContext(DataSetup.Options(ownerConnection, new FixedCurrentUser(null)));
        await ctx.Database.MigrateAsync(ct);
    }
}

/// <summary>Só para o "dotnet ef migrations add"; não conecta.</summary>
public sealed class DesignTimeFactory : IDesignTimeDbContextFactory<AppDbContext>
{
    public AppDbContext CreateDbContext(string[] args) =>
        new(DataSetup.Options("Host=localhost;Database=sanduleak;Username=sanduleak_owner", new FixedCurrentUser(null)));
}
