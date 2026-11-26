using Sanduleak.Core.Data;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Review;

/// <summary>Conta de revisor pelo comando "criar-revisor" (desenho: revisor nasce por comando, nunca por rota).</summary>
public static class RevisorAccounts
{
    public static async Task<bool> CreateAsync(string appConnection, string email, string phone, CancellationToken ct)
    {
        var normalizedEmail = ContactFormat.NormalizeEmail(email);
        var normalizedPhone = ContactFormat.NormalizePhone(phone);
        if (normalizedEmail is null || normalizedPhone is null)
        {
            return false;
        }

        await using var db = new AppDbContext(DataSetup.Options(appConnection, new FixedCurrentUser(null)));
        await using var tx = await db.Database.BeginTransactionAsync(ct);
        await using var cmd = await db.CommandAsync("""
            insert into identity.users (id, kind, email, phone, ingestion_account, created_at)
            values (@id, 'revisor', @e, @p, @acc, now())
            on conflict (email) do nothing
            """, ct);
        cmd.Parameters.AddWithValue("id", Guid.CreateVersion7());
        cmd.Parameters.AddWithValue("e", normalizedEmail);
        cmd.Parameters.AddWithValue("p", normalizedPhone);
        cmd.Parameters.AddWithValue("acc", Secrets.NewIngestionAccount());
        var created = await cmd.ExecuteNonQueryAsync(ct) == 1;
        await tx.CommitAsync(ct);
        return created;
    }
}
