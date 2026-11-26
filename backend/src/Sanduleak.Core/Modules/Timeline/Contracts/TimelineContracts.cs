using Sanduleak.Core.Data;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Timeline.Contracts;

/// <summary>Quem confere um documento registra a entrada dele na linha do tempo, na mesma transação.</summary>
public interface ITimeline
{
    /// <summary>Uma entrada por documento conferido: "exame" quando gerou resultado, "documento" quando não.</summary>
    Task RecordConferidoAsync(ChildId child, Guid documentId, UserId author, bool hasResults, CancellationToken ct);

    /// <summary>Documento sem leitura automática registrado à mão (D42): entrada "manual" com a data e o tipo informados.</summary>
    Task RecordManualAsync(ChildId child, Guid documentId, UserId author, DateOnly date, string type, CancellationToken ct);
}

/// <summary>Para quem grava fora de um pedido HTTP (o Worker), com o próprio contexto.</summary>
public static class Timelines
{
    public static ITimeline For(AppDbContext db, TimeProvider clock) => new TimelineWriter(db, clock);
}
