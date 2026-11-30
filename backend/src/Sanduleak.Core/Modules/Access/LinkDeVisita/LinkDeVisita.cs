using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Configuration;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Access.LinkDeVisita;

public sealed record AbrirVisitaRequest(string? DeviceId);

/// <summary>
/// Link de visita (D09, D66, v3 seção 7): a família gera na hora; vale 24 horas, dá leitura do histórico e envio, fica
/// preso ao primeiro aparelho, aparece no registro e pode ser cancelado. Gerar outro cancela o anterior. No back é uma
/// concessão de visita, nível "tudo", a um usuário visitante, com o mesmo prazo do link.
/// </summary>
public static class LinkDeVisita
{
    public static readonly TimeSpan Validade = TimeSpan.FromHours(24);

    public static async Task<IResult> Create(HttpContext http, AppDbContext db, IConfiguration config, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(config);
        var child = http.GetChild();
        var user = http.User.GetUserId()!.Value;
        var now = clock.GetUtcNow();
        await CancelActiveAsync(db, child, user, now, ct);

        var token = Secrets.NewToken();
        await using (var insert = await db.CommandAsync("""
            insert into access.visit_links (id, child_id, token_hash, created_by, created_at, expires_at)
            values (@id, @c, @h, @by, @now, @exp)
            """, ct))
        {
            insert.Parameters.AddWithValue("id", Guid.CreateVersion7());
            insert.Parameters.AddWithValue("c", child.Value);
            insert.Parameters.AddWithValue("h", Secrets.Hash(token));
            insert.Parameters.AddWithValue("by", user.Value);
            insert.Parameters.AddWithValue("now", now);
            insert.Parameters.AddWithValue("exp", now + Validade);
            await insert.ExecuteNonQueryAsync(ct);
        }

        var origin = (config["App:Origem"] ?? throw new InvalidOperationException("App:Origem não definida")).TrimEnd('/');
        return Results.Created((string?)null, new { link = $"{origin}/visita#v={token}", expiraEm = now + Validade });
    }

    public static async Task<IResult> Cancel(HttpContext http, AppDbContext db, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        await CancelActiveAsync(db, http.GetChild(), http.User.GetUserId()!.Value, clock.GetUtcNow(), ct);
        return Results.NoContent();
    }

    /// <summary>Cancela o link ativo e, se já foi aberto, revoga a concessão do visitante na mesma transação.</summary>
    private static async Task CancelActiveAsync(AppDbContext db, ChildId child, UserId by, DateTimeOffset now, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("""
            with cancelled as (
                update access.visit_links set cancelled_at = @now
                where child_id = @c and cancelled_at is null and expires_at > @now
                returning grant_id)
            update access.grants set revoked_at = @now, revoked_by = @by
            where id in (select grant_id from cancelled where grant_id is not null) and revoked_at is null
            """, ct);
        cmd.Parameters.AddWithValue("now", now);
        cmd.Parameters.AddWithValue("c", child.Value);
        cmd.Parameters.AddWithValue("by", by.Value);
        await cmd.ExecuteNonQueryAsync(ct);
    }

    public static async Task<IResult> Open(
        string token, AbrirVisitaRequest body, HttpContext http, AppDbContext db, ISessionStarter sessions, IOutbox outbox,
        IAuditLog audit, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(sessions);
        ArgumentNullException.ThrowIfNull(outbox);
        ArgumentNullException.ThrowIfNull(audit);
        if (body.DeviceId is null || !System.Text.RegularExpressions.Regex.IsMatch(body.DeviceId, "^[A-Za-z0-9_-]{1,64}$"))
        {
            return Problems.NotFound();
        }

        var now = clock.GetUtcNow();
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        await SetAsync(db, "app.visit_token", Convert.ToHexStringLower(Secrets.Hash(token ?? "")), ct);

        Guid id;
        Guid child;
        Guid createdBy;
        DateTimeOffset expires;
        string? device;
        Guid? visitor;
        await using (var find = await db.CommandAsync("""
            select id, child_id, created_by, expires_at, bound_device_id, visitor_id from access.visit_links
            where token_hash = access.visit_token() and cancelled_at is null and expires_at > @now
            for update
            """, ct))
        {
            find.Parameters.AddWithValue("now", now);
            await using var r = await find.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct))
            {
                return Problems.NotFound();
            }

            (id, child, createdBy, expires) = (r.GetGuid(0), r.GetGuid(1), r.GetGuid(2), r.GetFieldValue<DateTimeOffset>(3));
            device = r.IsDBNull(4) ? null : r.GetString(4);
            visitor = r.IsDBNull(5) ? null : r.GetGuid(5);
        }

        // Preso ao primeiro aparelho: outro aparelho recebe 404, sem sessão e sem aviso.
        if (device is not null)
        {
            if (device != body.DeviceId || visitor is null)
            {
                return Problems.NotFound();
            }

            await sessions.StartAsync(http!, new UserId(visitor.Value), body.DeviceId, dispositivoCompartilhado: false, ct);
            await tx.CommitAsync(ct);
            return Results.NoContent();
        }

        // O visitante não informa contato: a conta leva e-mail e celular sintéticos, que nunca recebem aviso.
        var user = await sessions.FindOrCreateAsync($"visita-{id:N}@visita.invalid", "+5500000000000", UserKind.Visitante, null, ct)
            ?? throw new InvalidOperationException("conta de visita com tipo inesperado");
        await SetAsync(db, "app.user_id", user.Value.ToString(), ct);
        // O link aberto grava antes o visitante e o id da concessão (a chave estrangeira é conferida no commit): a
        // política do banco só aceita essa concessão, desse visitante, uma vez só (R3-4).
        var grant = GrantId.New();
        await using (var open = await db.CommandAsync("""
            update access.visit_links set bound_device_id = @dev, visitor_id = @u, grant_id = @g, opened_at = @now where id = @id;
            insert into access.grants (id, child_id, grantee_id, level, kind, granted_by, granted_at, expires_at)
            values (@g, @c, @u, 'tudo', 'visita', @by, @now, @exp);
            """, ct))
        {
            open.Parameters.AddWithValue("g", grant.Value);
            open.Parameters.AddWithValue("c", child);
            open.Parameters.AddWithValue("u", user.Value);
            open.Parameters.AddWithValue("by", createdBy);
            open.Parameters.AddWithValue("now", now);
            open.Parameters.AddWithValue("exp", expires);
            open.Parameters.AddWithValue("dev", body.DeviceId);
            open.Parameters.AddWithValue("id", id);
            try
            {
                await open.ExecuteNonQueryAsync(ct);
            }
            catch (Npgsql.PostgresException e) when (e.SqlState == Npgsql.PostgresErrorCodes.InsufficientPrivilege)
            {
                // Vencido pelo relógio do banco no instante da abertura: o banco recusa e nada muda.
                return Problems.NotFound();
            }
        }

        await audit.RecordAsync(new AuditEntry(user, new ChildId(child), "visita.abrir", id.ToString(), AuditResult.Permitido), ct);
        await using (var guardians = await db.CommandAsync("select access.guardians_of(@c)", ct))
        {
            guardians.Parameters.AddWithValue("c", child);
            var ids = new List<Guid>();
            await using (var r = await guardians.ExecuteReaderAsync(ct))
            {
                while (await r.ReadAsync(ct))
                {
                    ids.Add(r.GetGuid(0));
                }
            }

            foreach (var guardian in ids)
            {
                await outbox.EnqueueAsync(new UserId(guardian), Channel.Email, NotificationTemplate.UsoDoLinkDeVisita, ct);
            }
        }

        await sessions.StartAsync(http!, user, body.DeviceId, dispositivoCompartilhado: false, ct);
        await tx.CommitAsync(ct);
        return Results.NoContent();
    }

    private static async Task SetAsync(AppDbContext db, string name, string value, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("select set_config(@n, @v, true)", ct);
        cmd.Parameters.AddWithValue("n", name);
        cmd.Parameters.AddWithValue("v", value);
        await cmd.ExecuteNonQueryAsync(ct);
    }
}
