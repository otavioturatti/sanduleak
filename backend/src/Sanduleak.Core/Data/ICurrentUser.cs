using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Data;

/// <summary>Quem faz o pedido. O banco recebe esse id em cada transação (segunda barreira, D68).</summary>
public interface ICurrentUser
{
    UserId? Id { get; }
}

/// <summary>Usuário fixo, para o Worker (sem pessoa) e para os testes.</summary>
public sealed class FixedCurrentUser(UserId? id) : ICurrentUser
{
    public UserId? Id { get; } = id;
}
