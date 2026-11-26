using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Children.SobreACrianca;

public sealed record SobreRequest(string? Conteudo);

/// <summary>
/// Cartão "Sobre a criança" (D61): GET devolve a versão mais nova; POST grava versão nova apontando para a anterior.
/// Nada se apaga nem se reescreve.
/// </summary>
public static class SobreACrianca
{
    public const int MaxChars = 4000;

    public static async Task<IResult> Get(HttpContext http, AppDbContext db, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        await using var cmd = await db.CommandAsync("""
            select id, content, author_id, created_at from children.about_versions
            where child_id = @c order by created_at desc, id desc limit 1
            """, ct);
        cmd.Parameters.AddWithValue("c", http.GetChild().Value);
        await using var r = await cmd.ExecuteReaderAsync(ct);
        if (!await r.ReadAsync(ct))
        {
            return Results.Ok(new { conteudo = (string?)null });
        }

        return Results.Ok(new
        {
            versaoId = r.GetGuid(0),
            conteudo = r.GetString(1),
            autor = r.GetGuid(2),
            criadoEm = r.GetFieldValue<DateTimeOffset>(3),
        });
    }

    public static async Task<IResult> Post(SobreRequest body, HttpContext http, AppDbContext db, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        var content = body.Conteudo?.Trim();
        if (content is not { Length: >= 1 and <= MaxChars })
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", "O texto precisa ter de 1 a 4000 caracteres.");
        }

        var id = Guid.CreateVersion7();
        await using var cmd = await db.CommandAsync("""
            insert into children.about_versions (id, child_id, content, author_id, created_at, supersedes_id)
            values (@id, @c, @t, @u, @now,
                    (select v.id from children.about_versions v where v.child_id = @c
                     order by v.created_at desc, v.id desc limit 1))
            """, ct);
        cmd.Parameters.AddWithValue("id", id);
        cmd.Parameters.AddWithValue("c", http.GetChild().Value);
        cmd.Parameters.AddWithValue("t", content);
        cmd.Parameters.AddWithValue("u", http.User.GetUserId()!.Value.Value);
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        await cmd.ExecuteNonQueryAsync(ct);
        return Results.Created($"/api/v1/children/{http.GetChild()}/about", new { versaoId = id });
    }
}
