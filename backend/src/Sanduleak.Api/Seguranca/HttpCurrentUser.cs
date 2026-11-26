using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Api.Seguranca;

/// <summary>A pessoa da sessão do pedido, para o banco receber em cada transação.</summary>
public sealed class HttpCurrentUser(IHttpContextAccessor accessor) : ICurrentUser
{
    public UserId? Id => accessor.HttpContext?.User.GetUserId();
}
