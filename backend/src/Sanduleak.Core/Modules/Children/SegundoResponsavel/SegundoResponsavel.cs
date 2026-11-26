using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Review.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Children.SegundoResponsavel;

/// <summary>
/// POST /children/{childId}/guardians (D04, D67, D70): um responsável aprovado pede o segundo, com e-mail, celular e as
/// duas provas. O pedido entra pendente na fila do time; o segundo só ganha poderes com o vínculo aprovado, e então tem
/// os mesmos poderes. Não existe rota para um responsável remover o outro.
/// </summary>
public static class SegundoResponsavel
{
    public static async Task<IResult> Handle(
        HttpContext http, AppDbContext db, IObjectStorage storage, IReviewQueue review, ISessionStarter accounts, IAuditLog audit,
        TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentNullException.ThrowIfNull(review);
        ArgumentNullException.ThrowIfNull(accounts);
        ArgumentNullException.ThrowIfNull(audit);
        if (!http.Request.HasFormContentType)
        {
            return Invalido("Envie um formulário com e-mail, celular e as duas provas.");
        }

        var form = await http.Request.ReadFormAsync(ct);
        var email = ContactFormat.NormalizeEmail(form["email"]);
        var phone = ContactFormat.NormalizePhone(form["celular"]);
        if (email is null || phone is null)
        {
            return Invalido("E-mail ou celular fora do formato.");
        }

        var (erro, arquivos) = await BondProofs.ValidateAsync(form, ct);
        if (erro is not null)
        {
            return Invalido(erro);
        }

        var second = await accounts.FindOrCreateAsync(email, phone, UserKind.Responsavel, null, ct);
        if (second is null)
        {
            return Problems.Of(StatusCodes.Status409Conflict, "conta_de_outro_tipo", "Esse e-mail já é de uma conta de outro tipo.");
        }

        var child = http.GetChild();
        await using (var exists = await db.CommandAsync(
            "select exists (select 1 from children.guardians where child_id = @c and user_id = @u)", ct))
        {
            exists.Parameters.AddWithValue("c", child.Value);
            exists.Parameters.AddWithValue("u", second.Value.Value);
            if ((bool)(await exists.ExecuteScalarAsync(ct))!)
            {
                return Problems.Of(StatusCodes.Status409Conflict, "ja_e_responsavel", "Essa pessoa já é responsável ou já foi pedida.");
            }
        }

        var keys = await BondProofs.UploadAsync(storage, arquivos, ct);
        await using (var insert = await db.CommandAsync("""
            insert into children.guardians (child_id, user_id, proof_result, created_at) values (@c, @u, 'pendente', @now)
            """, ct))
        {
            insert.Parameters.AddWithValue("c", child.Value);
            insert.Parameters.AddWithValue("u", second.Value.Value);
            insert.Parameters.AddWithValue("now", clock.GetUtcNow());
            await insert.ExecuteNonQueryAsync(ct);
        }

        await review.EnqueueBondAsync(child, second.Value, keys, ct);
        await audit.RecordAsync(new AuditEntry(http.User.GetUserId(), child, "responsavel.pedir", second.Value.ToString(),
            AuditResult.Permitido), ct);
        return Results.Created($"/api/v1/children/{child}/guardians", new { vinculo = "pendente" });
    }

    private static IResult Invalido(string title) => Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", title);
}
