using Sanduleak.Core.Shared;

using Sanduleak.Core.Data;

namespace Sanduleak.Core.Modules.Notifications.Contracts;

public enum Channel
{
    Email,
    Sms,
}

/// <summary>Modelos fixos (D63): nenhum leva nome de criança, nome de exame ou valor.</summary>
public enum NotificationTemplate
{
    LinkDeEntrada,
    NovidadeNoHistorico,
    CodigoDeAparelho,
    CodigoDoDia,
    CanalTrocado,
    Convite,
    PrimeiroAcesso,
    UsoDoLinkDeVisita,
    SolicitacaoDecidida,
}

/// <summary>O ponto de saída de avisos, com destino fixo (D63). Em desenvolvimento, grava em arquivo.</summary>
public interface INotificationSender
{
    Task SendAsync(Channel channel, string to, string text, CancellationToken ct);
}

/// <summary>Fila de avisos sem parâmetro, gravada na transação da ação. Segredo (link, código) nunca entra aqui.</summary>
public interface IOutbox
{
    Task EnqueueAsync(UserId user, Channel channel, NotificationTemplate template, CancellationToken ct);
}

/// <summary>O contato da pessoa no canal, para o envio dos avisos da fila.</summary>
public interface IContactDirectory
{
    Task<string?> FindAsync(UserId user, Channel channel, CancellationToken ct);
}

/// <summary>Para quem grava fora da transação do app (a conexão do papel sanduleak_review), com o próprio contexto.</summary>
public static class Outboxes
{
    public static IOutbox For(AppDbContext db, TimeProvider clock) => new Outbox(db, clock);
}
