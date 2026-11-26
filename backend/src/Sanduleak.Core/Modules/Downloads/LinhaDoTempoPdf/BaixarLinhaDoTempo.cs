using System.Globalization;
using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Downloads.LinhaDoTempoPdf;

/// <summary>
/// GET* /children/{childId}/downloads/timeline.pdf (D30): a linha do tempo em PDF só de texto (datas, tipos, autores e
/// situação), sem nenhum valor de exame e sem nome da criança. "Só os próprios": só as entradas da pessoa. O download
/// vai para a cadeia da criança.
/// </summary>
public static class BaixarLinhaDoTempo
{
    public const int MaxItems = 2000;
    private static readonly TimeSpan Brasilia = TimeSpan.FromHours(-3);

    public static async Task<IResult> Handle(HttpContext http, AppDbContext db, IAuditLog audit, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(audit);
        var user = http.User.GetUserId()!.Value;
        var child = http.GetChild();
        var lines = new List<string>();
        await using (var cmd = await db.CommandAsync("""
            select t.tipo, t.status, t.at, u.kind, u.display_name,
                   exists (select 1 from identity.verifications v where v.user_id = t.author_id and v.valid_until > now()),
                   t.informed_date, t.informed_type
            from (
                select e.kind as tipo, case e.kind when 'manual' then 'sem_leitura_automatica' else 'conferido' end as status,
                       e.created_at as at, e.author_id, e.informed_date, e.informed_type
                from timeline.entries e where e.child_id = @c
                union all
                select 'documento',
                       case when d.status in ('sem_leitura_automatica', 'nao_confirmado') then d.status else 'aguardando' end,
                       d.created_at, d.uploaded_by, null::date, null::text
                from documents.documents d
                where d.child_id = @c
                  and d.status in ('recebido', 'limpando', 'aguardando_leitura', 'lendo', 'aguardando_conferencia',
                                   'sem_leitura_automatica', 'nao_confirmado')
                  and not exists (select 1 from timeline.entries x where x.document_id = d.id)
            ) t
            join identity.users u on u.id = t.author_id
            where @all or t.author_id = @u
            order by t.at desc
            limit @limit
            """, ct))
        {
            cmd.Parameters.AddWithValue("c", child.Value);
            cmd.Parameters.AddWithValue("all", http.GetAccessDecision().Permission == Permission.Sim);
            cmd.Parameters.AddWithValue("u", user.Value);
            cmd.Parameters.AddWithValue("limit", MaxItems);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                var at = r.GetFieldValue<DateTimeOffset>(2).ToOffset(Brasilia);
                var author = r.IsDBNull(4) ? AuthorKind(r.GetString(3)) : $"{r.GetString(4)} ({AuthorKind(r.GetString(3))})";
                var seal = r.GetBoolean(5) ? ", verificado" : "";
                var informed = r.IsDBNull(6) ? "" : string.Create(CultureInfo.InvariantCulture,
                    $" ({r.GetString(7)}, de {DateOnly.FromDateTime(r.GetDateTime(6)):dd/MM/yyyy})");
                lines.Add(string.Create(CultureInfo.InvariantCulture,
                    $"{at:dd/MM/yyyy HH:mm}  {r.GetString(0)}{informed}  {r.GetString(1)}  por {author}{seal}"));
            }
        }

        var now = clock.GetUtcNow().ToOffset(Brasilia);
        lines.Insert(0, string.Create(CultureInfo.InvariantCulture, $"Gerado em {now:dd/MM/yyyy HH:mm} (horário de Brasília)."));
        lines.Insert(1, "");
        var pdf = SimplePdf.Write("Linha do tempo do histórico no Sanduleak", lines);
        await audit.RecordAsync(new AuditEntry(user, child, "download.linha_do_tempo", null, AuditResult.Permitido), ct);
        http.Response.Headers.CacheControl = "no-store";
        return Results.File(pdf, "application/pdf", "linha-do-tempo.pdf");
    }

    private static string AuthorKind(string kind) => kind switch
    {
        "responsavel" => "família",
        "escola" or "instrutor" => "escola",
        "visitante" => "visitante",
        _ => "profissional",
    };
}
