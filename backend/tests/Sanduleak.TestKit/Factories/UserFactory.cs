using System.Net.Http.Json;
using Npgsql;
using Sanduleak.Core.Shared;

namespace Sanduleak.TestKit;

/// <summary>Uma pessoa de teste já logada: o id, o e-mail fictício e o cliente HTTP com a sessão.</summary>
public sealed record TestUser(UserId Id, string Email, string Phone, HttpClient Client);

public static class UserFactory
{
    /// <summary>E-mail fictício e único, no domínio reservado .invalid.</summary>
    public static string NewEmail() => $"pessoa-{Guid.NewGuid():N}@exemplo.invalid";

    /// <summary>Celular fictício único: cada pessoa de teste recebe o próprio SMS falso.</summary>
    public static string NewPhone() => "+55349" + Random.Shared.NextInt64(10_000_000, 99_999_999);

    /// <summary>O aparelho com que as pessoas de teste entram (fica confiável depois do primeiro código).</summary>
    public const string TestDevice = "aparelho-teste";

    /// <summary>Entra por link com um e-mail novo: a conta nasce como responsável.</summary>
    public static async Task<TestUser> Responsavel(SanduleakApiFactory api)
    {
        ArgumentNullException.ThrowIfNull(api);
        var email = NewEmail();
        var phone = NewPhone();
        var client = await api.LoginAsync(email, phone);
        return new TestUser(await api.UserIdAsync(email), email, phone, client);
    }

    /// <summary>Profissional, escola, instrutor ou visitante: cria a conta direto no banco e entra por link.</summary>
    public static async Task<TestUser> OfKind(SanduleakApiFactory api, string kind)
    {
        ArgumentNullException.ThrowIfNull(api);
        var email = NewEmail();
        var phone = NewPhone();
        await using (var conn = new NpgsqlConnection(api.Database.OwnerConnection))
        {
            await conn.OpenAsync();
            await using var cmd = new NpgsqlCommand("""
                insert into identity.users (id, kind, email, phone, ingestion_account, created_at)
                values (@id, @k, @e, @p, @acc, now())
                """, conn);
            cmd.Parameters.AddWithValue("p", phone);
            cmd.Parameters.AddWithValue("id", Guid.CreateVersion7());
            cmd.Parameters.AddWithValue("k", kind);
            cmd.Parameters.AddWithValue("e", email);
            cmd.Parameters.AddWithValue("acc", Secrets.NewIngestionAccount());
            await cmd.ExecuteNonQueryAsync();
        }

        var client = await api.LoginAsync(email, phone);
        return new TestUser(await api.UserIdAsync(email), email, phone, client);
    }

    public static Task<TestUser> Profissional(SanduleakApiFactory api) => OfKind(api, "profissional");
}

public static class ApiClientExtensions
{
    /// <summary>Pede o link, confirma e, em aparelho novo, confirma o código que chegou por SMS falso.</summary>
    public static async Task<HttpClient> LoginAsync(this SanduleakApiFactory api, string email, string phone)
    {
        ArgumentNullException.ThrowIfNull(api);
        var client = api.CreateApiClient();
        (await client.PostAsJsonAsync("/api/v1/auth/link", new { email, celular = phone })).EnsureSuccessStatusCode();
        var token = api.LastLoginToken(email);
        var confirm = await client.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = UserFactory.TestDevice });
        confirm.EnsureSuccessStatusCode();
        if (confirm.StatusCode == System.Net.HttpStatusCode.Accepted)
        {
            (await client.PostAsJsonAsync("/api/v1/auth/device/confirm",
                new { token, deviceId = UserFactory.TestDevice, codigo = api.LastCode(phone) })).EnsureSuccessStatusCode();
        }

        return client;
    }

    /// <summary>Confirma o código do dia na sessão da pessoa (o SMS falso traz o código).</summary>
    public static async Task StepUpAsync(this SanduleakApiFactory api, TestUser user)
    {
        ArgumentNullException.ThrowIfNull(api);
        ArgumentNullException.ThrowIfNull(user);
        (await user.Client.PostAsJsonAsync("/api/v1/auth/step-up", new { })).EnsureSuccessStatusCode();
        (await user.Client.PostAsJsonAsync("/api/v1/auth/step-up", new { codigo = api.LastCode(user.Phone) })).EnsureSuccessStatusCode();
    }

    public static async Task<UserId> UserIdAsync(this SanduleakApiFactory api, string email)
    {
        ArgumentNullException.ThrowIfNull(api);
        await using var conn = new NpgsqlConnection(api.Database.OwnerConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select id from identity.users where email = @e", conn);
        cmd.Parameters.AddWithValue("e", email);
        return new UserId((Guid)(await cmd.ExecuteScalarAsync())!);
    }
}
