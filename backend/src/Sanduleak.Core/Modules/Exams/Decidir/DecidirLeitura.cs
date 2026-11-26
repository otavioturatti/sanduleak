using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Documents.Contracts;
using Microsoft.Extensions.Configuration;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Exams.Decidir;

public sealed record DecisaoRequest(string? Decisao, decimal? ValorCorrigido);

/// <summary>
/// POST /readings/{readingId}/decision: certo, corrigido (com valor na unidade padrão) ou "não é exame" (v3, seção 11).
/// Vale a última decisão até a página ser confirmada; depois, 409. Item sem conversão segura não aceita "certo".
/// </summary>
public static class DecidirLeitura
{
    public static async Task<IResult> Handle(
        Guid readingId, DecisaoRequest body, HttpContext http, AppDbContext db, IConfiguration config, TimeProvider clock,
        CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(body);
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");
        string? examCode;
        bool hasStdValue;
        await using (var cmd = await db.CommandAsync($"""
            select r.exam_code, r.std_value is not null, d.uploaded_by, p.confirmed_at is not null, d.status,
                   {FamilyValidation.ValidatedByUserSql}, {FamilyValidation.NotValidatedSql}
            from exams.readings r
            join documents.documents d on d.id = r.document_id
            join documents.pages p on p.document_id = r.document_id and p.number = r.page
            where r.id = @r
            for share of p
            """, ct))
        {
            cmd.Parameters.AddWithValue("r", readingId);
            cmd.Parameters.AddWithValue("u", user.Value);
            await using var r = await cmd.ExecuteReaderAsync(ct);
            // Documento não confirmado no prazo do revogado (D69) não recebe mais decisão.
            if (!await r.ReadAsync(ct) || !CanConfirm(http, r.GetGuid(2), user, r.GetBoolean(5)) || r.GetString(4) == "nao_confirmado"
                || (FamilyValidation.Required(config) && r.GetBoolean(6)))
            {
                return Problems.NotFound();
            }

            if (r.GetBoolean(3))
            {
                return Problems.Of(StatusCodes.Status409Conflict, "pagina_ja_confirmada", "A página já foi confirmada.");
            }

            examCode = r.IsDBNull(0) ? null : r.GetString(0);
            hasStdValue = r.GetBoolean(1);
        }

        var problem = body.Decisao switch
        {
            "nao_e_exame" => null,
            "certo" when examCode is null || !hasStdValue => "Este item não tem conversão segura: corrija o valor ou marque que não é exame.",
            "certo" => null,
            "corrigido" when body.ValorCorrigido is null => "Informe o valor corrigido.",
            "corrigido" when examCode is null => "O exame deste item não foi reconhecido: marque que não é exame.",
            "corrigido" => null,
            _ => "Decisão precisa ser certo, corrigido ou nao_e_exame.",
        };
        if (problem is not null)
        {
            return Problems.Of(StatusCodes.Status400BadRequest, "decisao_invalida", problem);
        }

        await using (var upsert = await db.CommandAsync("""
            insert into exams.decisions (reading_id, decision, corrected_value, decided_by, decided_at)
            values (@r, @d, @v, @u, @now)
            on conflict (reading_id) do update set decision = excluded.decision, corrected_value = excluded.corrected_value,
                decided_by = excluded.decided_by, decided_at = excluded.decided_at
            """, ct))
        {
            upsert.Parameters.AddWithValue("r", readingId);
            upsert.Parameters.AddWithValue("d", body.Decisao!);
            upsert.Parameters.AddWithValue("v", body.Decisao == "corrigido" ? body.ValorCorrigido! : DBNull.Value);
            upsert.Parameters.AddWithValue("u", user.Value);
            upsert.Parameters.AddWithValue("now", clock.GetUtcNow());
            await upsert.ExecuteNonQueryAsync(ct);
        }

        return Results.NoContent();
    }

    /// <summary>ConfirmarLeitura é "SoProprios" em todos os perfis: só quem enviou o documento (P26 em aberto).</summary>
    /// <summary>"Só os próprios" em ConfirmarLeitura: quem enviou, ou o profissional que validou o documento da família (D17).</summary>
    internal static bool CanConfirm(HttpContext http, Guid uploadedBy, UserId user, bool validatedByUser) =>
        http.GetAccessDecision().Permission == Permission.Sim || uploadedBy == user.Value || validatedByUser;
}
