using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Downloads.CopiaLimpa;

/// <summary>
/// GET* /documents/{documentId}/download (D30): a cópia limpa do motor, entregue pela API, sem cache. "Só os próprios":
/// só o que a pessoa enviou. Antes de o motor abrir, ou documento indisponível no motor: 404. O download vai para a
/// cadeia da criança com o documento como alvo.
/// </summary>
public static class BaixarCopiaLimpa
{
    private static readonly string[] ComCopia =
    [
        "aguardando_leitura", "lendo", "aguardando_conferencia", "sem_leitura_automatica", "conferido", "nao_confirmado",
    ];

    public static async Task<IResult> Handle(
        Guid documentId, HttpContext http, AppDbContext db, IIngestionClient ingestion, IAuditLog audit, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(ingestion);
        ArgumentNullException.ThrowIfNull(audit);
        var user = http.User.GetUserId()!.Value;
        string? protocol = null;
        await using (var tx = await db.Database.BeginTransactionAsync(ct))
        {
            await using var cmd = await db.CommandAsync(
                "select ingestion_protocol, status, uploaded_by from documents.documents where id = @d", ct);
            cmd.Parameters.AddWithValue("d", documentId);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            if (await r.ReadAsync(ct) && ComCopia.Contains(r.GetString(1))
                && (http.GetAccessDecision().Permission == Permission.Sim || r.GetGuid(2) == user.Value))
            {
                protocol = r.GetString(0);
            }
        }

        if (protocol is null)
        {
            return Problems.NotFound();
        }

        // A cópia pode ter 50 MB: a busca no motor roda sem transação e com a conexão devolvida ao pool.
        await db.ReleaseConnectionAsync();
        var pdf = await ingestion.GetCleanCopyAsync(protocol, ct);
        if (pdf is null)
        {
            return Problems.NotFound();
        }

        return await http.InChildTransactionAsync(async () =>
        {
            await audit.RecordAsync(
                new AuditEntry(user, http.GetChild(), "download.copia_limpa", documentId.ToString(), AuditResult.Permitido), ct);
            http.Response.Headers.CacheControl = "no-store";
            return Results.File(pdf, "application/pdf", $"documento-{documentId:N}.pdf");
        });
    }
}
