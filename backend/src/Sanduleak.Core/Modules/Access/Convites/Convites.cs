using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Configuration;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Modules.Review.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Access.Convites;

public sealed record ConvidarRequest(string? Contato, string? TipoContato, string? TipoUsuario, string? Nivel);

public sealed record AceitarRequest(
    string? Contato, string? Codigo, string? Nome, string? Email, string? Celular, string? DeviceId,
    bool? DispositivoCompartilhado, string? CodigoDoOutroContato);

/// <summary>
/// Convites (D07, v3 seção 7, proposta adotada): o link vai ao contato que a família informou e fica preso a ele.
/// Na aceitação, a pessoa repete o contato, o código de 6 dígitos vai a esse contato e só com ele a conta e a
/// concessão nascem. Convite encaminhado não recebe o código. Vale 7 dias, uso único, só com vínculo aprovado.
/// Conta nova: o outro contato digitado também recebe um código, e a conta só nasce com ele confirmado (achado R1-1).
/// </summary>
public static class Convites
{
    public static readonly TimeSpan Validade = TimeSpan.FromDays(7);
    private static readonly TimeSpan ValidadeDoCodigo = TimeSpan.FromMinutes(10);
    private const int MaxTentativas = 5;

    public static async Task<IResult> Create(
        ConvidarRequest body, HttpContext http, AppDbContext db, IConfiguration config, INotificationSender sender, TimeProvider clock,
        CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(sender);
        var contact = Normalize(body.TipoContato, body.Contato);
        if (contact is null || body.TipoUsuario is not ("profissional" or "escola" or "instrutor")
            || body.Nivel is not (null or "tudo" or "essencial"))
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", "Contato, tipo de usuário ou nível fora do formato.");
        }

        var token = Secrets.NewToken();
        var now = clock.GetUtcNow();
        var id = Guid.CreateVersion7();
        await using (var insert = await db.CommandAsync("""
            insert into access.invites (id, child_id, token_hash, level, user_kind, contact_channel, bound_contact_index,
                                        created_by, created_at, expires_at)
            values (@id, @c, @h, @l, @k, @ch, @idx, @by, @now, @exp)
            """, ct))
        {
            insert.Parameters.AddWithValue("id", id);
            insert.Parameters.AddWithValue("c", http.GetChild().Value);
            insert.Parameters.AddWithValue("h", Secrets.Hash(token));
            insert.Parameters.AddWithValue("l", body.Nivel ?? "essencial");
            insert.Parameters.AddWithValue("k", body.TipoUsuario);
            insert.Parameters.AddWithValue("ch", body.TipoContato!);
            insert.Parameters.AddWithValue("idx", Secrets.ContactIndex(IndexKey(config), contact));
            insert.Parameters.AddWithValue("by", http.User.GetUserId()!.Value.Value);
            insert.Parameters.AddWithValue("now", now);
            insert.Parameters.AddWithValue("exp", now + Validade);
            await insert.ExecuteNonQueryAsync(ct);
        }

        // O token vai no fragmento (#): o navegador não o manda a servidor nenhum ao abrir a página.
        var link = $"{Origin(config)}/convite#c={token}";
        await sender.SendAsync(Channel(body.TipoContato!), contact,
            Templates.Render(NotificationTemplate.Convite, new Dictionary<string, string> { ["link"] = link }), ct);
        return Results.Created($"/api/v1/children/{http.GetChild()}/invites/{id}", new { inviteId = id, expiraEm = now + Validade });
    }

    public static async Task<IResult> Accept(
        string token, AceitarRequest body, HttpContext http, AppDbContext db, IConfiguration config, INotificationSender sender,
        ISessionStarter sessions, IAuditLog audit, IReviewQueue reviewQueue, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(reviewQueue);
        ArgumentNullException.ThrowIfNull(sender);
        ArgumentNullException.ThrowIfNull(sessions);
        ArgumentNullException.ThrowIfNull(audit);
        var now = clock.GetUtcNow();
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        await SetAsync(db, "app.invite_token", Convert.ToHexStringLower(Secrets.Hash(token ?? "")), ct);

        Guid id;
        Guid child;
        string level;
        string kind;
        string channel;
        byte[] index;
        Guid createdBy;
        byte[]? codeHash;
        int attempts;
        byte[]? otherCodeHash;
        await using (var find = await db.CommandAsync("""
            select id, child_id, level, user_kind, contact_channel, bound_contact_index, created_by, code_hash, code_attempts,
                   case when other_code_expires_at > @now then other_code_hash end
            from access.invites
            where token_hash = access.invite_token() and accepted_at is null and expires_at > @now
              and (code_expires_at is null or code_expires_at > @now or @step1)
            for update
            """, ct))
        {
            find.Parameters.AddWithValue("now", now);
            find.Parameters.AddWithValue("step1", body.Codigo is null);
            await using var r = await find.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct))
            {
                return Invalido();
            }

            (id, child, level, kind, channel, index, createdBy) =
                (r.GetGuid(0), r.GetGuid(1), r.GetString(2), r.GetString(3), r.GetString(4), (byte[])r[5], r.GetGuid(6));
            codeHash = r.IsDBNull(7) ? null : (byte[])r[7];
            attempts = r.GetInt32(8);
            otherCodeHash = r.IsDBNull(9) ? null : (byte[])r[9];
        }

        var key = IndexKey(config);
        if (body.Codigo is null)
        {
            // Passo 1: a pessoa repete o contato; o código só sai se for o contato preso ao convite. A resposta é
            // a mesma nos dois casos, para o pedido não servir de teste de contato. Pedir outro código não zera as
            // tentativas: são 5 erros por convite, somados (revisão final do Plano 2).
            var contact = Normalize(channel, body.Contato);
            if (contact is not null && System.Security.Cryptography.CryptographicOperations.FixedTimeEquals(
                    Secrets.ContactIndex(key, contact), index))
            {
                var code = Secrets.NewCode();
                bool saved;
                await using (var save = await db.CommandAsync("""
                    update access.invites set code_hash = @c, code_expires_at = @exp
                    where id = @id and code_attempts < 5
                    """, ct))
                {
                    save.Parameters.AddWithValue("c", Secrets.CodeHash(token!, code));
                    save.Parameters.AddWithValue("exp", now + ValidadeDoCodigo);
                    save.Parameters.AddWithValue("id", id);
                    saved = await save.ExecuteNonQueryAsync(ct) == 1;
                }

                await tx.CommitAsync(ct);
                if (saved)
                {
                    await sender.SendAsync(Channel(channel), contact,
                        Templates.Render(NotificationTemplate.CodigoDeAparelho, new Dictionary<string, string> { ["codigo"] = code }), ct);
                }
            }

            return Results.Accepted();
        }

        // Passo 2: código certo e o contato do mesmo canal igual ao preso ao convite.
        var email = Normalize("email", body.Email);
        var phone = Normalize("celular", body.Celular);
        var bound = channel == "email" ? email : phone;
        var name = body.Nome?.Trim();
        if (codeHash is null || attempts >= MaxTentativas || !Secrets.CodeMatches(token!, body.Codigo, codeHash)
            || email is null || phone is null || bound is null || name is not { Length: >= 1 and <= 200 }
            || body.DeviceId is null || !System.Text.RegularExpressions.Regex.IsMatch(body.DeviceId, "^[A-Za-z0-9_-]{1,64}$")
            || !System.Security.Cryptography.CryptographicOperations.FixedTimeEquals(Secrets.ContactIndex(key, bound), index))
        {
            return await FailAsync(db, tx, id, ct);
        }

        // Conta que já existe: o convite prova só o contato preso a ele, não o outro canal da conta. Ela aceita com a
        // própria sessão aberta (entrou por link e código do aparelho); aceitar nunca abre sessão em conta existente.
        var existing = await sessions.FindByEmailAsync(email, ct);
        if (existing is not null && http.User.GetUserId() != existing)
        {
            return Problems.Of(StatusCodes.Status409Conflict, "entre_na_conta",
                "Esse e-mail já tem conta no Sanduleak. Entre nela e abra o convite de novo.");
        }

        // Conta nova (achado R1-1): o contato que não está preso ao convite entraria na conta como foi digitado. Ele recebe
        // o próprio código, preso a ele pelo hash (token e contato), e a conta só nasce com os dois códigos. Pedir de novo
        // manda outro código e não zera as tentativas: os erros somam nos mesmos 5 do convite.
        if (existing is null)
        {
            var (other, otherChannel) = channel == "email" ? (phone, "celular") : (email, "email");
            if (body.CodigoDoOutroContato is null)
            {
                var otherCode = Secrets.NewCode();
                await using (var save = await db.CommandAsync(
                    "update access.invites set other_code_hash = @c, other_code_expires_at = @exp where id = @id", ct))
                {
                    save.Parameters.AddWithValue("c", Secrets.CodeHash(token + ":" + other, otherCode));
                    save.Parameters.AddWithValue("exp", now + ValidadeDoCodigo);
                    save.Parameters.AddWithValue("id", id);
                    await save.ExecuteNonQueryAsync(ct);
                }

                await tx.CommitAsync(ct);
                await sender.SendAsync(Channel(otherChannel), other,
                    Templates.Render(NotificationTemplate.CodigoDeAparelho, new Dictionary<string, string> { ["codigo"] = otherCode }), ct);
                return Results.Accepted(value: new { precisaCodigo = true, canal = otherChannel == "email" ? "email" : "sms" });
            }

            if (otherCodeHash is null || !Secrets.CodeMatches(token + ":" + other, body.CodigoDoOutroContato, otherCodeHash))
            {
                return await FailAsync(db, tx, id, ct);
            }
        }

        var user = await sessions.FindOrCreateAsync(email, phone, UserKinds.Parse(kind), name, ct);
        if (user is null)
        {
            return Problems.Of(StatusCodes.Status409Conflict, "conta_de_outro_tipo", "Esse e-mail já é de uma conta de outro tipo.");
        }

        // O convite grava o id da concessão que gera: a política do banco só aceita essa, uma vez só (R3-4).
        await SetAsync(db, "app.user_id", user.Value.Value.ToString(), ct);
        await using (var accept = await db.CommandAsync("""
            update access.invites set accepted_by = @u, accepted_at = @now, grant_id = @g where id = @id;
            insert into access.grants (id, child_id, grantee_id, level, kind, granted_by, granted_at, expires_at)
            values (@g, @c, @u, @l, 'convite', @by, @now, @exp);
            """, ct))
        {
            accept.Parameters.AddWithValue("u", user.Value.Value);
            accept.Parameters.AddWithValue("now", now);
            accept.Parameters.AddWithValue("id", id);
            accept.Parameters.AddWithValue("g", GrantId.New().Value);
            accept.Parameters.AddWithValue("c", child);
            accept.Parameters.AddWithValue("l", level);
            accept.Parameters.AddWithValue("by", createdBy);
            accept.Parameters.AddWithValue("exp", now.AddMonths(12));
            try
            {
                await accept.ExecuteNonQueryAsync(ct);
            }
            catch (Npgsql.PostgresException e) when (e.SqlState == Npgsql.PostgresErrorCodes.UniqueViolation)
            {
                // Já tem concessão aberta nesta criança (ux_grants_open): o convite fica sem uso e nada muda.
                return Problems.Of(StatusCodes.Status409Conflict, "ja_tem_acesso", "Você já tem acesso a este histórico.");
            }
            catch (Npgsql.PostgresException e) when (e.SqlState == Npgsql.PostgresErrorCodes.InsufficientPrivilege)
            {
                // Vencido pelo relógio do banco no instante da aceitação: o banco recusa e nada muda.
                return Invalido();
            }
        }

        await audit.RecordAsync(new AuditEntry(user.Value, new ChildId(child), "convite.aceitar", id.ToString(), AuditResult.Permitido), ct);

        // Profissional sem selo válido entra na fila do time para o selo (D64); até lá os registros dele saem sem "verificado".
        if (kind == "profissional")
        {
            await reviewQueue.EnqueueSealAsync(user.Value, name!, ct);
        }
        if (existing is null)
        {
            await sessions.StartAsync(http, user.Value, body.DeviceId, body.DispositivoCompartilhado ?? false, ct);
        }

        await tx.CommitAsync(ct);
        return Results.NoContent();
    }

    /// <summary>Código ou contato errado: soma uma tentativa no convite (no máximo 5) e grava mesmo devolvendo erro.</summary>
    private static async Task<IResult> FailAsync(
        AppDbContext db, Microsoft.EntityFrameworkCore.Storage.IDbContextTransaction tx, Guid id, CancellationToken ct)
    {
        await using (var fail = await db.CommandAsync(
            "update access.invites set code_attempts = least(code_attempts + 1, 5) where id = @id", ct))
        {
            fail.Parameters.AddWithValue("id", id);
            await fail.ExecuteNonQueryAsync(ct);
        }

        await tx.CommitAsync(ct);
        return Problems.Of(StatusCodes.Status400BadRequest, "codigo_invalido", "Código ou contato não conferem com o convite.");
    }

    private static async Task SetAsync(AppDbContext db, string name, string value, CancellationToken ct)
    {
        await using var cmd = await db.CommandAsync("select set_config(@n, @v, true)", ct);
        cmd.Parameters.AddWithValue("n", name);
        cmd.Parameters.AddWithValue("v", value);
        await cmd.ExecuteNonQueryAsync(ct);
    }

    private static string? Normalize(string? channel, string? raw) => channel switch
    {
        "email" => ContactFormat.NormalizeEmail(raw),
        "celular" => ContactFormat.NormalizePhone(raw),
        _ => null,
    };

    private static Channel Channel(string channel) => channel == "email" ? Notifications.Contracts.Channel.Email : Notifications.Contracts.Channel.Sms;

    private static string IndexKey(IConfiguration config) =>
        config["App:ChaveDeIndice"] is { Length: >= 32 } key ? key : throw new InvalidOperationException("App:ChaveDeIndice ausente ou curta");

    private static string Origin(IConfiguration config) =>
        (config["App:Origem"] ?? throw new InvalidOperationException("App:Origem não definida")).TrimEnd('/');

    private static IResult Invalido() =>
        Problems.Of(StatusCodes.Status400BadRequest, "convite_invalido", "Convite inválido, usado ou vencido. Peça outro à família.");
}
