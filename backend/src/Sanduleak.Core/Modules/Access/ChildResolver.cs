using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Access;

/// <summary>
/// Descobre no servidor a criança dona do recurso. Cada chave de rota tem a consulta que leva até a criança;
/// os módulos que criam recursos (documentos, leituras, alertas) acrescentam a sua aqui.
/// </summary>
public sealed class ChildResolver(AppDbContext db) : IChildResolver
{
    // Por cima da RLS (funções estreitas): a criança dona é achada mesmo para quem não pode ver o recurso, para a
    // política negar e a negação ficar registrada na cadeia dela. Só o id sai; a resposta continua 404. Id que não leva
    // a uma criança existente, inclusive o childId, resolve como nulo: 404 sem registro e sem cadeia nova (R2-3).
    private static readonly (string Key, string Sql)[] Routes =
    [
        ("childId", "select access.existing_child(@id)"),
        ("documentId", "select access.owner_child('documento', @id)"),
        ("readingId", "select access.owner_child('leitura', @id)"),
        ("alertId", "select access.owner_child('alerta', @id)"),
    ];

    public async Task<ChildId?> ResolveAsync(RouteValueDictionary route, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(route);
        foreach (var (key, sql) in Routes)
        {
            if (!route.TryGetValue(key, out var raw) || !Guid.TryParse(raw?.ToString(), out var id))
            {
                continue;
            }

            await using var cmd = await db.CommandAsync(sql, ct);
            cmd.Parameters.AddWithValue("id", id);
            return await cmd.ExecuteScalarAsync(ct) is Guid child ? new ChildId(child) : null;
        }

        return null;
    }
}
