using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.School.Observacoes;

public sealed record ObservacaoRequest(string? Tema, string? Texto);

/// <summary>
/// POST /children/{childId}/observations (D79): a escola escreve o que observou, por tema. Só texto, até 1000
/// caracteres; nada se apaga. A família lê todas; cada escola, só as suas.
/// </summary>
public static class EscreverObservacao
{
    public const int MaxTheme = 100;
    public const int MaxChars = 1000;

    public static async Task<IResult> Handle(
        ObservacaoRequest body, HttpContext http, AppDbContext db, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        var theme = body.Tema?.Trim();
        var text = body.Texto?.Trim();
        if (theme is not { Length: >= 1 and <= MaxTheme } || text is not { Length: >= 1 and <= MaxChars })
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos",
                "Informe o tema (até 100 caracteres) e o texto (até 1000 caracteres).");
        }

        var id = Guid.CreateVersion7();
        await using var cmd = await db.CommandAsync("""
            insert into school.observations (id, child_id, author_id, theme, body, created_at)
            values (@id, @c, @u, @theme, @t, @now)
            """, ct);
        cmd.Parameters.AddWithValue("id", id);
        cmd.Parameters.AddWithValue("c", http.GetChild().Value);
        cmd.Parameters.AddWithValue("u", http.User.GetUserId()!.Value.Value);
        cmd.Parameters.AddWithValue("theme", theme);
        cmd.Parameters.AddWithValue("t", text);
        cmd.Parameters.AddWithValue("now", clock.GetUtcNow());
        await cmd.ExecuteNonQueryAsync(ct);
        return Results.Created($"/api/v1/children/{http.GetChild()}/school", new { observacaoId = id });
    }
}
