using Sanduleak.Core.Data;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Identity;

/// <summary>O contato da pessoa para os avisos da fila. Usado pelo Worker, que só lê id, e-mail e celular.</summary>
public sealed class ContactDirectory(Func<AppDbContext> createContext) : IContactDirectory
{
    public async Task<string?> FindAsync(UserId user, Channel channel, CancellationToken ct)
    {
        await using var db = createContext();
        var column = channel == Channel.Email ? "email" : "phone";
        await using var cmd = await db.CommandAsync($"select {column} from identity.users where id = @u", ct);
        cmd.Parameters.AddWithValue("u", user.Value);
        return (string?)await cmd.ExecuteScalarAsync(ct);
    }
}
