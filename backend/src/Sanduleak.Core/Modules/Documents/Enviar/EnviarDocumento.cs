using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Documents.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Documents.Enviar;

/// <summary>
/// POST /children/{childId}/documents: repassa os bytes ao módulo de ingestão sem abrir nem guardar o arquivo
/// (D73, contrato 8.1), com a Conta opaca de quem envia. Só com o protocolo aceito o documento nasce.
/// O nome do arquivo que veio do aparelho nunca é lido (D38).
/// </summary>
public static class EnviarDocumento
{
    /// <summary>50 MB, o mesmo teto do contrato (LIMITE_DE_BYTES).</summary>
    public const long MaxBytes = 52_428_800;

    public static async Task<IResult> Handle(
        Guid childId, HttpContext http, AppDbContext db, IIngestionClient ingestion, TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var length = http.Request.ContentLength;
        if (length is null or 0)
        {
            return Problems.Of(StatusCodes.Status411LengthRequired, "tamanho_ausente", "O envio precisa de Content-Length.");
        }

        if (length > MaxBytes)
        {
            return Problems.Of(StatusCodes.Status413PayloadTooLarge, "grande_demais", "O arquivo passa de 50 MB.");
        }

        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        string account;
        await using (var cmd = await db.CommandAsync("select ingestion_account from identity.users where id = @u", ct))
        {
            cmd.Parameters.AddWithValue("u", user.Value);
            account = (string)(await cmd.ExecuteScalarAsync(ct))!;
        }

        // O envio pode levar minutos: nenhuma transação aberta e a conexão volta ao pool enquanto o motor recebe.
        await db.ReleaseConnectionAsync();
        var outcome = await ingestion.SendAsync(http.Request.Body, length.Value, account, ct);
        if (outcome is SendOutcome.Busy)
        {
            return Problems.Of(StatusCodes.Status503ServiceUnavailable, "motor_ocupado", "O leitor está ocupado. Tente de novo em instantes.");
        }

        if (outcome is SendOutcome.Unavailable)
        {
            return Problems.Of(StatusCodes.Status503ServiceUnavailable, "motor_indisponivel", "O leitor está fora do ar. Tente de novo em instantes.");
        }

        if (outcome is not SendOutcome.Accepted accepted)
        {
            return Problems.Of(StatusCodes.Status502BadGateway, "motor_falhou", "O leitor não aceitou o envio.");
        }

        var document = DocumentId.New();
        var now = clock.GetUtcNow();
        var source = http.GetAccessDecision().Profile == AccessProfile.Responsavel ? "familia" : "profissional";
        return await http.InChildTransactionAsync(async () =>
        {
            await using (var insert = await db.CommandAsync("""
                insert into documents.documents
                    (id, child_id, uploaded_by, source, status, ingestion_protocol, module_state, next_poll_at, poll_interval_s,
                     created_at, updated_at)
                values (@id, @c, @u, @s, 'recebido', @p, 'recebido', @now, 2, @now, @now)
                """, ct))
            {
                insert.Parameters.AddWithValue("id", document.Value);
                insert.Parameters.AddWithValue("c", childId);
                insert.Parameters.AddWithValue("u", user.Value);
                insert.Parameters.AddWithValue("s", source);
                insert.Parameters.AddWithValue("p", accepted.Protocol);
                insert.Parameters.AddWithValue("now", now);
                await insert.ExecuteNonQueryAsync(ct);
            }

            return Results.Accepted($"/api/v1/documents/{document}",
                new { documentId = document.Value, status = DocumentStatuses.Code(DocumentStatus.Recebido) });
        });
    }
}
