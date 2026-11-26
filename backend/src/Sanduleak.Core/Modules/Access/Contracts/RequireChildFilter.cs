using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Access.Contracts;

/// <summary>Marca a rota com a ação da matriz que o filtro aplica (o teste da matriz lê daqui todas as rotas).</summary>
public sealed record RequireChildMetadata(ChildAction Action);

/// <summary>Como o filtro segura a transação durante a ação.</summary>
public enum ChildTransaction
{
    /// <summary>Uma transação do começo ao fim: decisão, ação e registro juntos.</summary>
    Held,

    /// <summary>
    /// Para ação com chamada lenta para fora (envio ao motor): a decisão fecha numa transação curta, a chamada roda sem
    /// transação aberta, e a ação grava o dado e o registro juntos numa segunda transação curta, por
    /// <see cref="RequireChildFilter.InChildTransactionAsync"/>.
    /// </summary>
    AfterSlowCall,
}

/// <summary>
/// Barreira 1 (v3, seção 9): toda rota com dado de criança passa aqui. Abre a transação, resolve a criança no
/// servidor, decide, roda a ação e grava o registro dentro da mesma transação. Negado: 404 com o registro da
/// negação. Ação que falha (exceção ou status 4xx/5xx) não deixa registro de algo que não aconteceu.
/// </summary>
public static class RequireChildFilter
{
    private const string DecisionKey = "sanduleak.decision";
    private const string ChildKey = "sanduleak.child";
    private const string ActionKey = "sanduleak.action";

    public static RouteHandlerBuilder RequireChild(
        this RouteHandlerBuilder builder, ChildAction action, ChildTransaction mode = ChildTransaction.Held)
    {
        ArgumentNullException.ThrowIfNull(builder);
        return builder.RequireAuthorization().WithMetadata(new RequireChildMetadata(action)).AddEndpointFilter(async (ctx, next) =>
        {
            var http = ctx.HttpContext;
            var ct = http.RequestAborted;
            var user = http.User.GetUserId() ?? throw new InvalidOperationException("rota de criança sem sessão");
            var services = http.RequestServices;
            var db = services.GetRequiredService<AppDbContext>();
            var audit = services.GetRequiredService<IAuditLog>();

            await using var tx = await db.Database.BeginTransactionAsync(ct);
            var child = await services.GetRequiredService<IChildResolver>().ResolveAsync(http.GetRouteData().Values, ct);
            var decision = child is null
                ? AccessDecision.Denied
                : await services.GetRequiredService<IAccessPolicy>().DecideAsync(user, child.Value, action, ct);

            if (!decision.Allowed)
            {
                if (child is not null)
                {
                    await audit.RecordAsync(new AuditEntry(user, child, ChildActions.Code(action), null, AuditResult.Negado), ct);
                }

                await tx.CommitAsync(ct);
                return Problems.NotFound();
            }

            http.Items[DecisionKey] = decision;
            http.Items[ChildKey] = child;
            http.Items[ActionKey] = action;
            if (mode == ChildTransaction.AfterSlowCall)
            {
                // Permitido não grava nada aqui: o registro sai junto com o dado, em InChildTransactionAsync.
                await tx.CommitAsync(ct);
                await tx.DisposeAsync();
                await db.ReleaseConnectionAsync();
                return await next(ctx);
            }

            var result = await next(ctx);
            if (result is IStatusCodeHttpResult { StatusCode: >= 400 })
            {
                await tx.RollbackAsync(ct);
                return result;
            }

            await NotifyFirstAccessAsync(services, db, decision.Profile, child!.Value, user, ct);
            await audit.RecordAsync(new AuditEntry(user, child, ChildActions.Code(action), null, AuditResult.Permitido), ct);
            await tx.CommitAsync(ct);
            return result;
        });
    }

    /// <summary>
    /// A segunda transação curta do modo <see cref="ChildTransaction.AfterSlowCall"/>: roda a gravação da ação e, se deu
    /// certo, o aviso de primeiro acesso e o registro "permitido", tudo junto. Status 4xx/5xx desfaz e não registra.
    /// Se o acesso caiu entre a decisão e a gravação, a política do banco recusa (42501) e a resposta é 404.
    /// </summary>
    public static async Task<IResult> InChildTransactionAsync(this HttpContext http, Func<Task<IResult>> work)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(work);
        var ct = http.RequestAborted;
        var services = http.RequestServices;
        var db = services.GetRequiredService<AppDbContext>();
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("rota de criança sem sessão");
        var action = http.Items[ActionKey] as ChildAction? ?? throw new InvalidOperationException("rota sem RequireChild");
        var child = http.GetChild();

        await using var tx = await db.Database.BeginTransactionAsync(ct);
        IResult result;
        try
        {
            result = await work();
        }
        catch (Npgsql.PostgresException e) when (e.SqlState == Npgsql.PostgresErrorCodes.InsufficientPrivilege)
        {
            await tx.RollbackAsync(ct);
            return Problems.NotFound();
        }

        if (result is IStatusCodeHttpResult { StatusCode: >= 400 })
        {
            await tx.RollbackAsync(ct);
            return result;
        }

        await NotifyFirstAccessAsync(services, db, http.GetAccessDecision().Profile, child, user, ct);
        await services.GetRequiredService<IAuditLog>()
            .RecordAsync(new AuditEntry(user, child, ChildActions.Code(action), null, AuditResult.Permitido), ct);
        await tx.CommitAsync(ct);
        return result;
    }

    /// <summary>
    /// Na primeira ação permitida de um profissional ou de uma escola na criança, cada responsável recebe o aviso
    /// PrimeiroAcesso, uma vez só (a marca e o aviso entram na transação da ação). O visitante já gera o aviso do link.
    /// </summary>
    private static async Task NotifyFirstAccessAsync(
        IServiceProvider services, AppDbContext db, AccessProfile? profile, ChildId child, UserId user, CancellationToken ct)
    {
        if (profile is not (AccessProfile.ProfissionalTudo or AccessProfile.ProfissionalEssencial or AccessProfile.Escola))
        {
            return;
        }

        await using (var mark = await db.CommandAsync("""
            insert into access.first_accesses (child_id, user_id, at) values (@c, @u, @now)
            on conflict (child_id, user_id) do nothing
            """, ct))
        {
            mark.Parameters.AddWithValue("c", child.Value);
            mark.Parameters.AddWithValue("u", user.Value);
            mark.Parameters.AddWithValue("now", services.GetRequiredService<TimeProvider>().GetUtcNow());
            if (await mark.ExecuteNonQueryAsync(ct) == 0)
            {
                return;
            }
        }

        var guardians = new List<Guid>();
        await using (var cmd = await db.CommandAsync("select access.guardians_of(@c)", ct))
        {
            cmd.Parameters.AddWithValue("c", child.Value);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            while (await r.ReadAsync(ct))
            {
                guardians.Add(r.GetGuid(0));
            }
        }

        var outbox = services.GetRequiredService<IOutbox>();
        foreach (var guardian in guardians)
        {
            await outbox.EnqueueAsync(new UserId(guardian), Channel.Email, NotificationTemplate.PrimeiroAcesso, ct);
        }
    }

    /// <summary>Rotas da própria pessoa, sem criança: só abrem a transação (o banco recebe quem é).</summary>
    public static RouteHandlerBuilder RequireUserTransaction(this RouteHandlerBuilder builder)
    {
        ArgumentNullException.ThrowIfNull(builder);
        return builder.RequireAuthorization().AddEndpointFilter(async (ctx, next) =>
        {
            var db = ctx.HttpContext.RequestServices.GetRequiredService<AppDbContext>();
            await using var tx = await db.Database.BeginTransactionAsync(ctx.HttpContext.RequestAborted);
            var result = await next(ctx);
            if (result is IStatusCodeHttpResult { StatusCode: >= 400 })
            {
                await tx.RollbackAsync(ctx.HttpContext.RequestAborted);
                return result;
            }

            await tx.CommitAsync(ctx.HttpContext.RequestAborted);
            return result;
        });
    }

    public static AccessDecision GetAccessDecision(this HttpContext http)
    {
        ArgumentNullException.ThrowIfNull(http);
        return http.Items[DecisionKey] as AccessDecision ?? throw new InvalidOperationException("rota sem RequireChild");
    }

    public static ChildId GetChild(this HttpContext http)
    {
        ArgumentNullException.ThrowIfNull(http);
        return http.Items[ChildKey] as ChildId? ?? throw new InvalidOperationException("rota sem RequireChild");
    }
}
