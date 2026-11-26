using Microsoft.EntityFrameworkCore;

namespace Sanduleak.Core.Data;

/// <summary>Um contexto só (v3, seção 3): o dado e o registro de acessos na mesma transação.</summary>
public sealed class AppDbContext(DbContextOptions<AppDbContext> options) : DbContext(options)
{
    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        ArgumentNullException.ThrowIfNull(modelBuilder);
        modelBuilder.ApplyConfigurationsFromAssembly(typeof(AppDbContext).Assembly);
    }
}
