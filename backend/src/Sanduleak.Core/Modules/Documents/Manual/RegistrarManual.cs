using System.Globalization;
using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Timeline.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Documents.Manual;

public sealed record ManualRequest(string? Data, string? Tipo);

/// <summary>
/// POST /documents/{documentId}/manual (D42): o motor não leu nada; quem enviou informa a data e o tipo do documento e
/// nasce a entrada "manual" na linha do tempo, sem dado clínico. Só quem enviou (os outros: 404). Só em documento sem
/// leitura automática e uma vez: documento com leitura ou já registrado dá 409.
/// </summary>
public static class RegistrarManual
{
    public const int MaxTipo = 100;

    /// <summary>"Até hoje" é o dia civil de Brasília (UTC-3 fixo), como no código do dia.</summary>
    private static readonly TimeSpan Brasilia = TimeSpan.FromHours(-3);

    public static async Task<IResult> Handle(
        Guid documentId, ManualRequest body, HttpContext http, AppDbContext db, ITimeline timeline, IAuditLog audit, TimeProvider clock,
        CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(timeline);
        ArgumentNullException.ThrowIfNull(audit);
        var type = body.Tipo?.Trim();
        if (!DateOnly.TryParseExact(body.Data, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var date)
            || date > DateOnly.FromDateTime(clock.GetUtcNow().ToOffset(Brasilia).DateTime) || type is not { Length: >= 1 and <= MaxTipo })
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos",
                "Informe a data (AAAA-MM-DD, até hoje) e o tipo do documento (até 100 caracteres).");
        }

        var user = http.User.GetUserId()!.Value;
        await using (var cmd = await db.CommandAsync("""
            select d.uploaded_by, d.status,
                   exists (select 1 from exams.readings r where r.document_id = d.id),
                   exists (select 1 from timeline.entries e where e.document_id = d.id)
            from documents.documents d where d.id = @d
            for update of d
            """, ct))
        {
            cmd.Parameters.AddWithValue("d", documentId);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            if (!await r.ReadAsync(ct) || r.GetGuid(0) != user.Value)
            {
                return Problems.NotFound();
            }

            if (r.GetString(1) != "sem_leitura_automatica" || r.GetBoolean(2) || r.GetBoolean(3))
            {
                return Problems.Of(StatusCodes.Status409Conflict, "documento_com_leitura",
                    "Só documento sem leitura automática, e uma vez, recebe registro à mão.");
            }
        }

        try
        {
            await timeline.RecordManualAsync(http.GetChild(), documentId, user, date, type, ct);
        }
        catch (Npgsql.PostgresException e) when (e.SqlState == Npgsql.PostgresErrorCodes.UniqueViolation)
        {
            // Dois registros ao mesmo tempo: o segundo leu antes do primeiro gravar; o índice único decide.
            return Problems.Of(StatusCodes.Status409Conflict, "documento_com_leitura",
                "Só documento sem leitura automática, e uma vez, recebe registro à mão.");
        }
        await audit.RecordAsync(new AuditEntry(user, http.GetChild(), "documento.manual", documentId.ToString(), AuditResult.Permitido), ct);
        return Results.Created($"/api/v1/documents/{documentId}", new { documentId });
    }
}
