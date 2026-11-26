using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Timeline.Registros;

/// <param name="Verificado">o autor tem selo válido do time (D64); falso para família e para quem não tem selo.</param>
/// <param name="DataInformada">só na entrada "manual" (D42): a data que quem enviou informou.</param>
/// <param name="TipoInformado">só na entrada "manual": o tipo de documento informado (texto curto, sem dado clínico).</param>
public sealed record RegistroDto(
    string Tipo, string Status, DateTimeOffset Data, Guid? Autor, bool Verificado, Guid DocumentId, DateOnly? DataInformada,
    string? TipoInformado);

public sealed record LinhaDoTempoResponse(IReadOnlyList<RegistroDto> Items, string? NextCursor);

/// <summary>
/// GET /children/{childId}/timeline: entradas conferidas mais os documentos ainda não conferidos, que saem de
/// documents como "aguardando" só com data e documentId (D16, D22). Nenhum valor de exame. Quem tem "só os próprios"
/// na matriz recebe só o que enviou. Do mais novo para o mais antigo, por cursor.
/// </summary>
public static class LinhaDoTempo
{
    public static async Task<IResult> Handle(string? cursor, HttpContext http, AppDbContext db, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var after = Cursor.Decode(cursor);
        if (cursor is not null && after is null)
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "cursor_invalido", "O cursor não é válido.");
        }

        var rows = new List<(RegistroDto Item, Guid Id)>();
        await using var cmd = await db.CommandAsync("""
            select t.tipo, t.status, t.at, t.author_id, t.document_id, t.id,
                   exists (select 1 from identity.verifications v where v.user_id = t.author_id and v.valid_until > now()),
                   t.informed_date, t.informed_type
            from (
                select e.kind as tipo, case e.kind when 'manual' then 'sem_leitura_automatica' else 'conferido' end as status,
                       e.created_at as at, e.author_id, e.document_id, e.id, e.informed_date, e.informed_type
                from timeline.entries e where e.child_id = @c
                union all
                select 'documento',
                       case when d.status in ('sem_leitura_automatica', 'nao_confirmado') then d.status else 'aguardando' end,
                       d.created_at, d.uploaded_by, d.id, d.id, null::date, null::text
                from documents.documents d
                where d.child_id = @c
                  and d.status in ('recebido', 'limpando', 'aguardando_leitura', 'lendo', 'aguardando_conferencia',
                                   'sem_leitura_automatica', 'nao_confirmado')
                  and not exists (select 1 from timeline.entries x where x.document_id = d.id)
            ) t
            where (@all or t.author_id = @u) and (@first or (t.at, t.id) < (@at, @id))
            order by t.at desc, t.id desc
            limit @limit
            """, ct);
        cmd.Parameters.AddWithValue("c", http.GetChild().Value);
        cmd.Parameters.AddWithValue("all", http.GetAccessDecision().Permission == Permission.Sim);
        cmd.Parameters.AddWithValue("u", http.User.GetUserId()!.Value.Value);
        cmd.Parameters.AddWithValue("first", after is null);
        cmd.Parameters.AddWithValue("at", after?.At ?? DateTimeOffset.UnixEpoch);
        cmd.Parameters.AddWithValue("id", after?.Id ?? Guid.Empty);
        cmd.Parameters.AddWithValue("limit", Cursor.PageSize + 1);
        await using (var r = await cmd.ExecuteReaderAsync(ct))
        {
            while (await r.ReadAsync(ct))
            {
                var status = r.GetString(1);
                rows.Add((new RegistroDto(r.GetString(0), status, r.GetFieldValue<DateTimeOffset>(2),
                    status == "aguardando" ? null : r.GetGuid(3), status != "aguardando" && r.GetBoolean(6), r.GetGuid(4),
                    r.IsDBNull(7) ? null : DateOnly.FromDateTime(r.GetDateTime(7)), r.IsDBNull(8) ? null : r.GetString(8)), r.GetGuid(5)));
            }
        }

        string? next = null;
        if (rows.Count > Cursor.PageSize)
        {
            rows.RemoveAt(rows.Count - 1);
            next = Cursor.Encode(rows[^1].Item.Data, rows[^1].Id);
        }

        return Results.Ok(new LinhaDoTempoResponse([.. rows.Select(x => x.Item)], next));
    }
}
