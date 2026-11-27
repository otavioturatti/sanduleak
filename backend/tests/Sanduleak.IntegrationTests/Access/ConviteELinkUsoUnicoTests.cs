using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Access;

/// <summary>
/// Segunda barreira do convite e do link de visita (validação do back, R3-4): cada um gera uma concessão, uma vez só,
/// para quem aceitou ou abriu, dentro do prazo pelo relógio do banco. O convite e o link gravam o id da concessão que
/// geraram, e a política só aceita a concessão com esse id. Revogada a concessão, o token não serve para recriá-la.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class ConviteELinkUsoUnicoTests(SanduleakApiFactory api)
{
    private const string InsertGrant = """
        insert into access.grants (id, child_id, grantee_id, level, kind, granted_by, granted_at, expires_at)
        values (@id, @c, @u, @l, @k, @by, now(), @exp)
        """;

    private static string TokenHash(string token) => Convert.ToHexStringLower(Secrets.Hash(token));

    private async Task<int> InsertGrantAsync(UserId user, string setting, string token, Guid id, TestChild child, string level, string kind,
        DateTimeOffset? expiresAt)
    {
        await using var app = await ComoApp.BeginAsync(api.Database, user, (setting, TokenHash(token)));
        var rows = await app.ExecAsync(InsertGrant, ("id", id), ("c", child.Id.Value), ("u", user.Value), ("l", level), ("k", kind),
            ("by", child.Guardian.Id.Value), ("exp", expiresAt));
        await app.CommitAsync();
        return rows;
    }

    private async Task<T> AdminScalarAsync<T>(string sql, params (string Name, object Value)[] parameters)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(sql, conn);
        foreach (var (name, value) in parameters)
        {
            cmd.Parameters.AddWithValue(name, value);
        }

        return (T)(await cmd.ExecuteScalarAsync())!;
    }

    /// <summary>
    /// O prazo do link é conferido pelo relógio do banco: o relógio falso da API anda (só para frente) até o now() do
    /// banco, para o link que a API gera valer também para ele.
    /// </summary>
    private async Task AlignClockWithDatabaseAsync()
    {
        var gap = await AdminScalarAsync<DateTime>("select now()") - api.Clock.GetUtcNow().UtcDateTime;
        if (gap > TimeSpan.Zero)
        {
            api.Clock.Advance(gap);
        }
    }

    private async Task<(TestChild Child, string Email, string Token)> InviteAsync()
    {
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var email = UserFactory.NewEmail();
        var invited = await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = email, tipoContato = "email", tipoUsuario = "profissional", nivel = "tudo" });
        Assert.Equal(HttpStatusCode.Created, invited.StatusCode);
        return (child, email, api.LastInviteToken(email));
    }

    private static async Task<string> VisitLinkAsync(TestChild child)
    {
        var created = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/visit-links", null);
        Assert.Equal(HttpStatusCode.Created, created.StatusCode);
        var link = (await created.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("link").GetString()!;
        return link[(link.IndexOf("#v=", StringComparison.Ordinal) + 3)..];
    }

    [Fact]
    public async Task Given_invite_accepted_and_grant_revoked_When_accepter_inserts_grant_by_hand_Then_refused()
    {
        // Given: aceite pela API, depois a família revoga pela API.
        var (child, email, token) = await InviteAsync();
        var accepter = api.CreateApiClient();
        // Conta nova: código do convite e, depois, o código que chegou no celular digitado (três pedidos).
        await accepter.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new { contato = email });
        var codigo = api.LastCode(email);
        var celular = UserFactory.NewPhone();
        var askedOther = await accepter.PostAsJsonAsync($"/api/v1/invites/{token}/accept",
            new { codigo, nome = "Pessoa Fictícia", email, celular, deviceId = "aparelho-convite" });
        Assert.Equal(HttpStatusCode.Accepted, askedOther.StatusCode);
        var accepted = await accepter.PostAsJsonAsync($"/api/v1/invites/{token}/accept",
            new { codigo, nome = "Pessoa Fictícia", email, celular, deviceId = "aparelho-convite", codigoDoOutroContato = api.LastCode(celular) });
        Assert.Equal(HttpStatusCode.NoContent, accepted.StatusCode);
        var user = await api.UserIdAsync(email);
        var first = await AdminScalarAsync<Guid>(
            "select id from access.grants where child_id = @c and grantee_id = @u", ("c", child.Id.Value), ("u", user.Value));
        Assert.Equal(HttpStatusCode.NoContent, (await child.Guardian.Client.DeleteAsync($"/api/v1/children/{child.Id}/grants/{first}")).StatusCode);
        var other = await new TestData(api.Database).UserAsync("profissional");

        // When
        var anotherId = await Assert.ThrowsAsync<PostgresException>(() =>
            InsertGrantAsync(user, "app.invite_token", token, Guid.CreateVersion7(), child, "tudo", "convite", api.Clock.GetUtcNow().AddMonths(12)));
        var withoutExpiry = await Assert.ThrowsAsync<PostgresException>(() =>
            InsertGrantAsync(user, "app.invite_token", token, Guid.CreateVersion7(), child, "tudo", "convite", null));
        var sameId = await Assert.ThrowsAsync<PostgresException>(() =>
            InsertGrantAsync(user, "app.invite_token", token, first, child, "tudo", "convite", api.Clock.GetUtcNow().AddMonths(12)));
        var otherPerson = await Assert.ThrowsAsync<PostgresException>(() =>
            InsertGrantAsync(other, "app.invite_token", token, Guid.CreateVersion7(), child, "tudo", "convite", api.Clock.GetUtcNow().AddMonths(12)));

        // Then: a concessão do convite já existe (o mesmo id esbarra na chave); qualquer outra é recusada.
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, anotherId.SqlState);
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, withoutExpiry.SqlState);
        Assert.Equal(PostgresErrorCodes.UniqueViolation, sameId.SqlState);
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, otherPerson.SqlState);
        Assert.Equal(HttpStatusCode.NotFound, (await accepter.GetAsync($"/api/v1/children/{child.Id}/exams")).StatusCode);
    }

    [Fact]
    public async Task Given_invite_expired_by_db_clock_When_accepting_by_hand_Then_grant_refused()
    {
        // Given: convite ainda não usado, vencido pelo relógio do banco.
        var (child, _, token) = await InviteAsync();
        await new TestData(api.Database).ExecAsync(
            "update access.invites set expires_at = now() - interval '1 minute' where token_hash = @h", ("h", Secrets.Hash(token)));
        var user = await new TestData(api.Database).UserAsync("profissional");
        var grant = Guid.CreateVersion7();

        // When: o mesmo que a aceitação faz, na mesma ordem.
        await using var app = await ComoApp.BeginAsync(api.Database, user, ("app.invite_token", TokenHash(token)));
        var accepted = await app.ExecAsync("""
            update access.invites set accepted_by = @u, accepted_at = now(), grant_id = @g where token_hash = access.invite_token()
            """, ("u", user.Value), ("g", grant));
        var error = await Assert.ThrowsAsync<PostgresException>(() => app.ExecAsync(InsertGrant,
            ("id", grant), ("c", child.Id.Value), ("u", user.Value), ("l", "tudo"), ("k", "convite"), ("by", child.Guardian.Id.Value),
            ("exp", api.Clock.GetUtcNow().AddMonths(12))));

        // Then
        Assert.Equal(1, accepted);
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, error.SqlState);
    }

    [Fact]
    public async Task Given_visit_link_opened_and_grant_revoked_When_visitor_or_other_inserts_grant_by_hand_Then_refused()
    {
        // Given: a família gera o link, o visitante abre pela API e lê; a família revoga a concessão (sem cancelar o link).
        await AlignClockWithDatabaseAsync();
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var token = await VisitLinkAsync(child);
        var visitorClient = api.CreateApiClient();
        var opened = await visitorClient.PostAsJsonAsync($"/api/v1/visit-links/{token}/open", new { deviceId = "aparelho-visita" });
        var examsWithGrant = (await visitorClient.GetAsync($"/api/v1/children/{child.Id}/exams")).StatusCode;
        var visitor = new UserId(await AdminScalarAsync<Guid>("select visitor_id from access.visit_links where child_id = @c", ("c", child.Id.Value)));
        var grant = await AdminScalarAsync<Guid>("select grant_id from access.visit_links where child_id = @c", ("c", child.Id.Value));
        var expires = await AdminScalarAsync<DateTime>("select expires_at from access.visit_links where child_id = @c", ("c", child.Id.Value));
        var revoked = await child.Guardian.Client.DeleteAsync($"/api/v1/children/{child.Id}/grants/{grant}");
        var other = await new TestData(api.Database).UserAsync("visitante");

        // When
        var byVisitor = await Assert.ThrowsAsync<PostgresException>(() =>
            InsertGrantAsync(visitor, "app.visit_token", token, Guid.CreateVersion7(), child, "tudo", "visita", new DateTimeOffset(expires)));
        var byOther = await Assert.ThrowsAsync<PostgresException>(() =>
            InsertGrantAsync(other, "app.visit_token", token, Guid.CreateVersion7(), child, "tudo", "visita", new DateTimeOffset(expires)));

        // Then: o caminho da API passa; depois da revogação, o token não recria a concessão para ninguém.
        Assert.Equal((HttpStatusCode.NoContent, HttpStatusCode.OK, HttpStatusCode.NoContent), (opened.StatusCode, examsWithGrant, revoked.StatusCode));
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, byVisitor.SqlState);
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, byOther.SqlState);
        Assert.Equal(HttpStatusCode.NotFound, (await visitorClient.GetAsync($"/api/v1/children/{child.Id}/exams")).StatusCode);
    }

    [Fact]
    public async Task Given_visit_link_expired_by_db_clock_When_opening_by_hand_Then_grant_refused()
    {
        // Given: link ainda não aberto, vencido pelo relógio do banco.
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var token = await VisitLinkAsync(child);
        await new TestData(api.Database).ExecAsync(
            "update access.visit_links set expires_at = now() - interval '1 minute' where token_hash = @h", ("h", Secrets.Hash(token)));
        var expires = await AdminScalarAsync<DateTime>("select expires_at from access.visit_links where child_id = @c", ("c", child.Id.Value));
        var visitor = await new TestData(api.Database).UserAsync("visitante");
        var grant = Guid.CreateVersion7();

        // When: o mesmo que a abertura faz, na mesma ordem.
        await using var app = await ComoApp.BeginAsync(api.Database, visitor, ("app.visit_token", TokenHash(token)));
        var bound = await app.ExecAsync("""
            update access.visit_links set bound_device_id = 'aparelho-visita', visitor_id = @u, grant_id = @g, opened_at = now()
            where token_hash = access.visit_token()
            """, ("u", visitor.Value), ("g", grant));
        var error = await Assert.ThrowsAsync<PostgresException>(() => app.ExecAsync(InsertGrant,
            ("id", grant), ("c", child.Id.Value), ("u", visitor.Value), ("l", "tudo"), ("k", "visita"), ("by", child.Guardian.Id.Value),
            ("exp", new DateTimeOffset(expires))));

        // Then
        Assert.Equal(1, bound);
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, error.SqlState);
    }
}
