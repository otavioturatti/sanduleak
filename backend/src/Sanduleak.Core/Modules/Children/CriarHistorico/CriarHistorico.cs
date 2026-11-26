using System.Globalization;
using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Review.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Children.CriarHistorico;

/// <summary>
/// POST /children (D67): cria a criança com quem pediu como responsável pendente, guarda as duas provas no
/// armazenamento S3 (sem abrir, nome do arquivo descartado) e põe o pedido na fila do time.
/// O histórico só vale depois do vínculo aprovado.
/// </summary>
public static class CriarHistorico
{
    public const long ProvaMaxBytes = BondProofs.MaxBytes;

    public static async Task<IResult> Handle(
        HttpContext http, AppDbContext db, IObjectStorage storage, IReviewQueue review, IAuditLog audit,
        TimeProvider clock, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(http);
        var user = http.User.GetUserId() ?? throw new InvalidOperationException("sem sessão");

        // O revisor confere vínculos; não cria histórico (viraria responsável pela própria decisão).
        if (http.User.GetKind() == UserKind.Revisor)
        {
            return Problems.NotFound();
        }

        if (!http.Request.HasFormContentType)
        {
            return Invalido("Envie um formulário com nome, data de nascimento e as duas provas.");
        }

        var form = await http.Request.ReadFormAsync(ct);
        var nome = form["nome"].ToString().Trim();
        var hoje = DateOnly.FromDateTime(clock.GetUtcNow().UtcDateTime);
        if (nome.Length is < 1 or > 200
            || !DateOnly.TryParseExact(form["dataNascimento"].ToString(), "yyyy-MM-dd", CultureInfo.InvariantCulture,
                DateTimeStyles.None, out var nascimento)
            || nascimento > hoje || nascimento.Year < 1900)
        {
            return Invalido("Nome ou data de nascimento fora do formato.");
        }

        var (erro, arquivos) = await BondProofs.ValidateAsync(form, ct);
        if (erro is not null)
        {
            return Invalido(erro);
        }

        var keys = await BondProofs.UploadAsync(storage, arquivos, ct);
        var child = ChildId.New();
        var now = clock.GetUtcNow();
        await using (var cmd = await db.CommandAsync("""
            insert into children.children (id, name, birth_date, created_by, created_at)
            values (@id, @n, @b, @u, @now);
            insert into children.guardians (child_id, user_id, proof_result, created_at)
            values (@id, @u, 'pendente', @now);
            """, ct))
        {
            cmd.Parameters.AddWithValue("id", child.Value);
            cmd.Parameters.AddWithValue("n", nome);
            cmd.Parameters.AddWithValue("b", nascimento);
            cmd.Parameters.AddWithValue("u", user.Value);
            cmd.Parameters.AddWithValue("now", now);
            await cmd.ExecuteNonQueryAsync(ct);
        }

        await review.EnqueueBondAsync(child, user, keys, ct);
        await audit.RecordAsync(new AuditEntry(user, child, "crianca.criar", null, AuditResult.Permitido), ct);
        return Results.Created($"/api/v1/children/{child}", new { childId = child.Value, vinculo = "pendente" });
    }

    private static IResult Invalido(string title) =>
        Problems.Of(StatusCodes.Status400BadRequest, "dados_invalidos", title);
}
