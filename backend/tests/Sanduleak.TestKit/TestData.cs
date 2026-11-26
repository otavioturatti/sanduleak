using Npgsql;
using Sanduleak.Core.Shared;

namespace Sanduleak.TestKit;

/// <summary>Dado fictício montado direto no banco, pelo superusuário, por fora das políticas.</summary>
public sealed class TestData(DatabaseFixture db)
{
    public async Task<UserId> UserAsync(string kind)
    {
        var id = UserId.New();
        await ExecAsync("""
            insert into identity.users (id, kind, email, phone, ingestion_account, created_at)
            values (@id, @k, @e, '+5534999990000', @acc, now())
            """, ("id", id.Value), ("k", kind), ("e", UserFactory.NewEmail()), ("acc", Secrets.NewIngestionAccount()));
        return id;
    }

    public async Task<ChildId> ChildAsync(UserId guardian, bool approved)
    {
        var id = ChildId.New();
        await ExecAsync("""
            insert into children.children (id, name, birth_date, created_by, created_at)
            values (@id, 'Criança Fictícia', date '2020-03-14', @g, now());
            insert into children.guardians (child_id, user_id, proof_result, created_at)
            values (@id, @g, @r, now());
            """, ("id", id.Value), ("g", guardian.Value), ("r", approved ? "aprovado" : "pendente"));
        return id;
    }

    public async Task<GrantId> GrantAsync(ChildId child, UserId grantee, string level, string kind = "convite",
        DateTimeOffset? expiresAt = null)
    {
        var id = GrantId.New();
        await ExecAsync("""
            insert into access.grants (id, child_id, grantee_id, level, kind, granted_by, granted_at, expires_at)
            values (@id, @c, @u, @l, @k, @u, now(), @exp)
            """, ("id", id.Value), ("c", child.Value), ("u", grantee.Value), ("l", level), ("k", kind),
            ("exp", (object?)expiresAt ?? DBNull.Value));
        return id;
    }

    public Task RevokeAsync(GrantId grant) =>
        ExecAsync("update access.grants set revoked_at = now() where id = @id", ("id", grant.Value));

    /// <summary>Os resultados dos eventos da cadeia da criança, em ordem.</summary>
    public async Task<List<string>> AuditResultsAsync(ChildId child)
    {
        await using var conn = new NpgsqlConnection(db.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select result from audit.events where child = @c order by seq", conn);
        cmd.Parameters.AddWithValue("c", child.Value);
        var results = new List<string>();
        await using var reader = await cmd.ExecuteReaderAsync();
        while (await reader.ReadAsync())
        {
            results.Add(reader.GetString(0));
        }

        return results;
    }

    public async Task ExecAsync(string sql, params (string Name, object Value)[] parameters)
    {
        ArgumentNullException.ThrowIfNull(parameters);
        await using var conn = new NpgsqlConnection(db.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(sql, conn);
        foreach (var (name, value) in parameters)
        {
            cmd.Parameters.AddWithValue(name, value);
        }

        await cmd.ExecuteNonQueryAsync();
    }
}
