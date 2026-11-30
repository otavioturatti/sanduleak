using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Exams.Contracts;

/// <summary>
/// Quem pode confirmar a leitura de um documento (P26 em aberto): quem enviou, quem validou o documento da família
/// (D17), ou alguém com permissão Sim em ConfirmarLeitura. Mesma regra de Exams\Decidir\DecidirLeitura.CanConfirm,
/// na pasta Contracts para outros módulos (Documents, Timeline) mostrarem "posso conferir" sem repetir a conta.
/// </summary>
public static class ConfirmationPolicy
{
    public static bool CanConfirm(Permission confirmarLeituraPermission, Guid uploadedBy, UserId user, bool validatedByUser) =>
        confirmarLeituraPermission == Permission.Sim || uploadedBy == user.Value || validatedByUser;
}
