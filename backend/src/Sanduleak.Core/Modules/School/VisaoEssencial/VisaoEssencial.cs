using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.School.VisaoEssencial;

public sealed record SobreDto(string Conteudo, DateTimeOffset CriadoEm);

public sealed record AlertaDaEscolaDto(Guid AlertId, string Texto, string Origem, DateTimeOffset CriadoEm, bool Lido);

public sealed record ObservacaoDto(Guid ObservacaoId, string Tema, string Texto, Guid Autor, DateTimeOffset CriadoEm);

public sealed record VisaoDaEscolaResponse(
    SobreDto? Sobre, IReadOnlyList<AlertaDaEscolaDto> Alertas, IReadOnlyList<ObservacaoDto> Observacoes);

/// <summary>
/// GET /children/{childId}/school (D79): o que a escola precisa e nada de exame. O cartão "Sobre a criança" na versão
/// mais nova, os alertas abertos que a pessoa escreveu ou recebeu e as observações (a escola vê as suas; a família,
/// todas). As políticas do banco repetem o corte de cada lista.
/// </summary>
public static class VisaoEssencial
{
    public const int MaxItems = 200;

    public static async Task<IResult> Handle(HttpContext http, AppDbContext db, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var child = http.GetChild().Value;
        var user = http.User.GetUserId()!.Value.Value;
        var all = http.GetAccessDecision().Profile == AccessProfile.Responsavel;

        SobreDto? about = null;
        await using (var cmd = await db.CommandAsync("""
            select content, created_at from children.about_versions
            where child_id = @c order by created_at desc, id desc limit 1
            """, ct))
        {
            cmd.Parameters.AddWithValue("c", child);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            if (await r.ReadAsync(ct))
            {
                about = new SobreDto(r.GetString(0), r.GetFieldValue<DateTimeOffset>(1));
            }
        }

        var alerts = new List<AlertaDaEscolaDto>();
        await using (var cmd = await db.CommandAsync("""
            select a.id, a.body, a.origin, a.created_at,
                   not exists (select 1 from alerts.recipients r
                               where r.alert_id = a.id and r.user_id = @u and r.acked_at is null) as lido
            from alerts.alerts a
            where a.child_id = @c and a.closed_at is null
              and (@all or a.author_id = @u
                   or exists (select 1 from alerts.recipients r where r.alert_id = a.id and r.user_id = @u))
            order by lido, a.created_at desc, a.id desc
            limit @limit
            """, ct))
        {
            cmd.Parameters.AddWithValue("c", child);
            cmd.Parameters.AddWithValue("u", user);
            cmd.Parameters.AddWithValue("all", all);
            cmd.Parameters.AddWithValue("limit", MaxItems);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                alerts.Add(new AlertaDaEscolaDto(r.GetGuid(0), r.GetString(1), r.GetString(2), r.GetFieldValue<DateTimeOffset>(3), r.GetBoolean(4)));
            }
        }

        var observations = new List<ObservacaoDto>();
        await using (var cmd = await db.CommandAsync("""
            select o.id, o.theme, o.body, o.author_id, o.created_at from school.observations o
            where o.child_id = @c and (@all or o.author_id = @u)
            order by o.created_at desc, o.id desc
            limit @limit
            """, ct))
        {
            cmd.Parameters.AddWithValue("c", child);
            cmd.Parameters.AddWithValue("u", user);
            cmd.Parameters.AddWithValue("all", all);
            cmd.Parameters.AddWithValue("limit", MaxItems);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                observations.Add(new ObservacaoDto(r.GetGuid(0), r.GetString(1), r.GetString(2), r.GetGuid(3), r.GetFieldValue<DateTimeOffset>(4)));
            }
        }

        return Results.Ok(new VisaoDaEscolaResponse(about, alerts, observations));
    }
}
