using System.Globalization;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Audit.Consultar;

public sealed record EventoDto(long Seq, DateTimeOffset Quando, Guid? Quem, string? TipoDeConta, string Acao, string Resultado);

public sealed record RegistroResponse(IReadOnlyList<EventoDto> Items, string? NextCursor);

/// <summary>
/// GET /children/{childId}/audit (D39): quem fez o quê na criança, do mais novo para o mais antigo. A família vê
/// tudo, inclusive as negações; os outros, só os eventos em que são o ator. O corte é feito duas vezes: aqui e dentro
/// de access.audit_of, a única leitura do registro aberta ao papel da aplicação. Nunca conteúdo clínico.
/// </summary>
public static class ConsultarRegistro
{
    public static RouteGroupBuilder MapAudit(this RouteGroupBuilder api)
    {
        ArgumentNullException.ThrowIfNull(api);
        api.MapGet("/children/{childId:guid}/audit", Handle).RequireChild(ChildAction.RegistroDeAcessos).WithTags("Registro de acessos");
        return api;
    }

    public static async Task<IResult> Handle(string? cursor, HttpContext http, AppDbContext db, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        long? before = null;
        if (cursor is not null)
        {
            if (!long.TryParse(cursor, NumberStyles.None, CultureInfo.InvariantCulture, out var seq) || seq < 1)
            {
                return Problems.Of(StatusCodes.Status400BadRequest, "cursor_invalido", "O cursor não é válido.");
            }

            before = seq;
        }

        var rows = new List<(EventoDto Item, long Seq)>();
        await using var cmd = await db.CommandAsync("""
            select e.seq, e.at, e.actor, e.actor_kind, e.action, e.result
            from access.audit_of(@c, @before, @limit) e
            where @all or e.actor = @u
            order by e.seq desc
            """, ct);
        cmd.Parameters.AddWithValue("c", http.GetChild().Value);
        cmd.Parameters.Add(new Npgsql.NpgsqlParameter("before", NpgsqlTypes.NpgsqlDbType.Bigint) { Value = (object?)before ?? DBNull.Value });
        cmd.Parameters.AddWithValue("limit", Cursor.PageSize + 1);
        cmd.Parameters.AddWithValue("all", http.GetAccessDecision().Permission == Permission.Sim);
        cmd.Parameters.AddWithValue("u", http.User.GetUserId()!.Value.Value);
        await using (var r = await cmd.ExecuteReaderAsync(ct))
        {
            while (await r.ReadAsync(ct))
            {
                rows.Add((new EventoDto(r.GetInt64(0), r.GetFieldValue<DateTimeOffset>(1), r.IsDBNull(2) ? null : r.GetGuid(2),
                    r.IsDBNull(3) ? null : r.GetString(3), r.GetString(4), r.GetString(5)), r.GetInt64(0)));
            }
        }

        string? next = null;
        if (rows.Count > Cursor.PageSize)
        {
            rows.RemoveAt(rows.Count - 1);
            next = rows[^1].Seq.ToString(CultureInfo.InvariantCulture);
        }

        return Results.Ok(new RegistroResponse([.. rows.Select(x => x.Item)], next));
    }
}
