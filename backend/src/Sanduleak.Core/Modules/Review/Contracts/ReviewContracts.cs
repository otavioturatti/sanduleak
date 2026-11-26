using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Review.Contracts;

/// <summary>Fila de conferência do time (D64, D67). Quem pede só põe o item; quem decide é o revisor.</summary>
public interface IReviewQueue
{
    Task EnqueueBondAsync(ChildId child, UserId subject, IReadOnlyList<string> evidenceKeys, CancellationToken ct);

    /// <summary>Pede o selo do profissional (D64), se ele não tem selo válido nem pedido pendente.</summary>
    Task EnqueueSealAsync(UserId subject, string name, CancellationToken ct);
}

public static class ReviewBuckets
{
    /// <summary>Provas de vínculo, apagadas depois da conferência (D67).</summary>
    public const string Vinculo = "vinculo";
}
