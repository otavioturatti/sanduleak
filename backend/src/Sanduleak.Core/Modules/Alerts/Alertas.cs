using System.Text.Json;
using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Alerts;

/// <param name="Texto">de 1 a 1000 caracteres, sem link.</param>
/// <param name="Destinatarios">a palavra "todos" ou uma lista de ids de quem tem acesso à criança.</param>
public sealed record EscreverAlertaRequest(string? Texto, JsonElement? Destinatarios);

public sealed record DestinatarioDto(Guid UserId, DateTimeOffset? CienteEm);

public sealed record AlertaDto(
    Guid AlertId, string Texto, string Origem, Guid Autor, bool Verificado, DateTimeOffset CriadoEm, DateTimeOffset? EncerradoEm,
    bool Lido, IReadOnlyList<DestinatarioDto> Destinatarios);

public sealed record AlertasResponse(IReadOnlyList<AlertaDto> Items);

/// <summary>
/// Alertas da criança (v3, seção 8): só texto, sem link, e não passam pela IA. A família e o visitante leem todos; os
/// outros, os que escreveram ou receberam. O destinatário marca "ciente"; só o autor encerra. O aviso aos destinatários
/// é o modelo fixo NovidadeNoHistorico, sem o texto.
/// </summary>
public static class Alertas
{
    public const int MaxChars = 1000;
    public const int MaxItems = 200;
    private static readonly string[] LinkMarks = ["http://", "https://", "www."];

    public static async Task<IResult> List(HttpContext http, AppDbContext db, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId()!.Value.Value;
        var alerts = new List<(Guid Id, string Body, string Origin, Guid Author, DateTimeOffset At, DateTimeOffset? Closed, bool Read, bool Verified)>();
        await using (var cmd = await db.CommandAsync("""
            select a.id, a.body, a.origin, a.author_id, a.created_at, a.closed_at,
                   not exists (select 1 from alerts.recipients r
                               where r.alert_id = a.id and r.user_id = @u and r.acked_at is null) as lido,
                   exists (select 1 from identity.verifications v where v.user_id = a.author_id and v.valid_until > now())
            from alerts.alerts a
            where a.child_id = @c
              and (@all or a.author_id = @u
                   or exists (select 1 from alerts.recipients r where r.alert_id = a.id and r.user_id = @u))
            order by lido, a.created_at desc, a.id desc
            limit @limit
            """, ct))
        {
            cmd.Parameters.AddWithValue("c", http.GetChild().Value);
            cmd.Parameters.AddWithValue("u", user);
            cmd.Parameters.AddWithValue("all", http.GetAccessDecision().Permission == Permission.Sim);
            cmd.Parameters.AddWithValue("limit", MaxItems);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                alerts.Add((r.GetGuid(0), r.GetString(1), r.GetString(2), r.GetGuid(3), r.GetFieldValue<DateTimeOffset>(4),
                    r.IsDBNull(5) ? null : r.GetFieldValue<DateTimeOffset>(5), r.GetBoolean(6), r.GetBoolean(7)));
            }
        }

        // A política do banco decide quais linhas de destinatário a pessoa vê: autor e família, todas; os outros, a própria.
        var recipients = new Dictionary<Guid, List<DestinatarioDto>>();
        await using (var cmd = await db.CommandAsync("""
            select r.alert_id, r.user_id, r.acked_at from alerts.recipients r
            where r.alert_id = any(@ids) order by r.user_id
            """, ct))
        {
            cmd.Parameters.AddWithValue("ids", alerts.Select(a => a.Id).ToArray());
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                var id = r.GetGuid(0);
                if (!recipients.TryGetValue(id, out var list))
                {
                    recipients[id] = list = [];
                }

                list.Add(new DestinatarioDto(r.GetGuid(1), r.IsDBNull(2) ? null : r.GetFieldValue<DateTimeOffset>(2)));
            }
        }

        return Results.Ok(new AlertasResponse([.. alerts.Select(a => new AlertaDto(
            a.Id, a.Body, a.Origin, a.Author, a.Verified, a.At, a.Closed, a.Read, recipients.GetValueOrDefault(a.Id) ?? []))]));
    }

    public static async Task<IResult> Create(
        EscreverAlertaRequest body, HttpContext http, AppDbContext db, IOutbox outbox, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(outbox);
        var text = body.Texto?.Trim();
        if (text is not { Length: >= 1 and <= MaxChars })
        {
            return Invalido("O alerta precisa ter de 1 a 1000 caracteres.");
        }

        if (LinkMarks.Any(mark => text.Contains(mark, StringComparison.OrdinalIgnoreCase)))
        {
            return Invalido("O alerta é só texto: não pode ter link.");
        }

        if (!TryReadRecipients(body.Destinatarios, out var chosen))
        {
            return Invalido("Destinatários deve ser \"todos\" ou uma lista de pessoas com acesso.");
        }

        var user = http.User.GetUserId()!.Value;
        var child = http.GetChild();
        var people = new HashSet<Guid>();
        await using (var cmd = await db.CommandAsync("select access.people_of(@c)", ct))
        {
            cmd.Parameters.AddWithValue("c", child.Value);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                people.Add(r.GetGuid(0));
            }
        }

        people.Remove(user.Value);
        if (chosen is not null && (chosen.Count == 0 || !chosen.IsSubsetOf(people)))
        {
            return Invalido("Destinatários deve ser \"todos\" ou uma lista de pessoas com acesso.");
        }

        var id = Guid.CreateVersion7();
        var now = clock.GetUtcNow();
        await using (var insert = await db.CommandAsync("""
            insert into alerts.alerts (id, child_id, author_id, origin, body, created_at) values (@id, @c, @u, @o, @t, @now)
            """, ct))
        {
            insert.Parameters.AddWithValue("id", id);
            insert.Parameters.AddWithValue("c", child.Value);
            insert.Parameters.AddWithValue("u", user.Value);
            insert.Parameters.AddWithValue("o", Origin(http.GetAccessDecision().Profile));
            insert.Parameters.AddWithValue("t", text);
            insert.Parameters.AddWithValue("now", now);
            await insert.ExecuteNonQueryAsync(ct);
        }

        foreach (var recipient in chosen ?? people)
        {
            await using (var insert = await db.CommandAsync("""
                insert into alerts.recipients (alert_id, user_id, child_id, author_id) values (@a, @r, @c, @u)
                """, ct))
            {
                insert.Parameters.AddWithValue("a", id);
                insert.Parameters.AddWithValue("r", recipient);
                insert.Parameters.AddWithValue("c", child.Value);
                insert.Parameters.AddWithValue("u", user.Value);
                await insert.ExecuteNonQueryAsync(ct);
            }

            await outbox.EnqueueAsync(new UserId(recipient), Channel.Email, NotificationTemplate.NovidadeNoHistorico, ct);
        }

        return Results.Created($"/api/v1/children/{child}/alerts", new { alertId = id });
    }

    public static async Task<IResult> Ack(Guid alertId, HttpContext http, AppDbContext db, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        await using var cmd = await db.CommandAsync("""
            update alerts.recipients set acked_at = coalesce(acked_at, @now) where alert_id = @a and user_id = @u
            """, ct);
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        cmd.Parameters.AddWithValue("a", alertId);
        cmd.Parameters.AddWithValue("u", http.User.GetUserId()!.Value.Value);
        return await cmd.ExecuteNonQueryAsync(ct) == 1 ? Results.NoContent() : Problems.NotFound();
    }

    public static async Task<IResult> Close(Guid alertId, HttpContext http, AppDbContext db, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        await using var cmd = await db.CommandAsync("""
            update alerts.alerts set closed_at = coalesce(closed_at, @now) where id = @a and author_id = @u
            """, ct);
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        cmd.Parameters.AddWithValue("a", alertId);
        cmd.Parameters.AddWithValue("u", http.User.GetUserId()!.Value.Value);
        return await cmd.ExecuteNonQueryAsync(ct) == 1 ? Results.NoContent() : Problems.NotFound();
    }

    /// <summary>Nulo em <paramref name="chosen"/> quer dizer "todos".</summary>
    private static bool TryReadRecipients(JsonElement? raw, out HashSet<Guid>? chosen)
    {
        chosen = null;
        if (raw is not { } value || value.ValueKind == JsonValueKind.Null)
        {
            return false;
        }

        if (value.ValueKind == JsonValueKind.String)
        {
            return value.GetString() == "todos";
        }

        if (value.ValueKind != JsonValueKind.Array || value.GetArrayLength() > MaxItems)
        {
            return false;
        }

        chosen = [];
        foreach (var item in value.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.String || !item.TryGetGuid(out var id))
            {
                return false;
            }

            chosen.Add(id);
        }

        return true;
    }

    private static string Origin(AccessProfile? profile) => profile switch
    {
        AccessProfile.Responsavel => "familia",
        AccessProfile.Escola => "escola",
        _ => "profissional",
    };

    private static IResult Invalido(string title) => Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", title);
}
