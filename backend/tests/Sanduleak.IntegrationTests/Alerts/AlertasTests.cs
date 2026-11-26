using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Alerts;

[Collection(ApiCompartilhada.Name)]
public sealed class AlertasTests(SanduleakApiFactory api)
{
    private const string Texto = "Trazer o caderno de anotações na próxima consulta.";

    private async Task<(TestChild Child, TestUser Professional)> ChildWithProfessionalAsync(string level = "tudo")
    {
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(child.Id, professional.Id, level);
        return (child, professional);
    }

    private static Task<HttpResponseMessage> PostAsync(HttpClient client, TestChild child, string texto, object? destinatarios = null) =>
        client.PostAsJsonAsync($"/api/v1/children/{child.Id}/alerts", new { texto, destinatarios = destinatarios ?? "todos" });

    private static async Task<Guid> CreatedAsync(Task<HttpResponseMessage> post)
    {
        var response = await post;
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        return (await response.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("alertId").GetGuid();
    }

    private static async Task<List<JsonElement>> ListAsync(HttpClient client, TestChild child) =>
        [.. (await client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/alerts")).GetProperty("items").EnumerateArray()];

    private async Task<List<string>> OutboxAsync(TestUser user)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(
            "select o::text from notify.outbox o where user_id = @u and template = 'novidade_no_historico'", conn);
        cmd.Parameters.AddWithValue("u", user.Id.Value);
        var rows = new List<string>();
        await using var r = await cmd.ExecuteReaderAsync();
        while (await r.ReadAsync())
        {
            rows.Add(r.GetString(0));
        }

        return rows;
    }

    [Fact]
    public async Task Given_text_1000_chars_When_posting_Then_201_and_1001_Then_400()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));

        // When
        var limit = await PostAsync(child.Guardian.Client, child, new string('a', 1000));
        var over = await PostAsync(child.Guardian.Client, child, new string('a', 1001));
        var empty = await PostAsync(child.Guardian.Client, child, "   ");

        // Then
        Assert.Equal(HttpStatusCode.Created, limit.StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, over.StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, empty.StatusCode);
    }

    [Theory]
    [InlineData("Veja em http://exemplo.invalid")]
    [InlineData("Veja em HTTPS://exemplo.invalid")]
    [InlineData("Veja em www.exemplo.invalid")]
    public async Task Given_text_with_link_When_posting_Then_400(string texto)
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));

        // When
        var response = await PostAsync(child.Guardian.Client, child, texto);

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Empty(await ListAsync(child.Guardian.Client, child));
    }

    [Fact]
    public async Task Given_family_When_closing_professional_alert_Then_404_and_still_open()
    {
        // Given (Foco 4)
        var (child, professional) = await ChildWithProfessionalAsync();
        var alert = await CreatedAsync(PostAsync(professional.Client, child, Texto));

        // When
        var byFamily = await child.Guardian.Client.PostAsync($"/api/v1/alerts/{alert}/close", null);

        // Then
        Assert.Equal(HttpStatusCode.NotFound, byFamily.StatusCode);
        var open = Assert.Single(await ListAsync(child.Guardian.Client, child));
        Assert.Equal(JsonValueKind.Null, open.GetProperty("encerradoEm").ValueKind);
        Assert.Equal("profissional", open.GetProperty("origem").GetString());

        var byAuthor = await professional.Client.PostAsync($"/api/v1/alerts/{alert}/close", null);
        Assert.Equal(HttpStatusCode.NoContent, byAuthor.StatusCode);
        Assert.NotEqual(JsonValueKind.Null,
            Assert.Single(await ListAsync(child.Guardian.Client, child)).GetProperty("encerradoEm").ValueKind);
    }

    [Fact]
    public async Task Given_recipient_acks_When_author_lists_Then_sees_who_acked()
    {
        // Given
        var (child, professional) = await ChildWithProfessionalAsync("essencial");
        var alert = await CreatedAsync(PostAsync(child.Guardian.Client, child, Texto, new[] { professional.Id.Value }));
        var before = Assert.Single(await ListAsync(professional.Client, child));

        // When
        var ack = await professional.Client.PostAsync($"/api/v1/alerts/{alert}/ack", null);

        // Then
        Assert.Equal(HttpStatusCode.NoContent, ack.StatusCode);
        Assert.False(before.GetProperty("lido").GetBoolean());
        Assert.Equal("familia", before.GetProperty("origem").GetString());
        var seen = Assert.Single(await ListAsync(child.Guardian.Client, child));
        var recipient = Assert.Single(seen.GetProperty("destinatarios").EnumerateArray());
        Assert.Equal(professional.Id.Value, recipient.GetProperty("userId").GetGuid());
        Assert.NotEqual(JsonValueKind.Null, recipient.GetProperty("cienteEm").ValueKind);
        Assert.True(Assert.Single(await ListAsync(professional.Client, child)).GetProperty("lido").GetBoolean());
    }

    [Fact]
    public async Task Given_unread_and_read_alerts_When_listing_Then_unread_first()
    {
        // Given
        var (child, professional) = await ChildWithProfessionalAsync();
        var older = await CreatedAsync(PostAsync(child.Guardian.Client, child, "Primeiro aviso."));
        var read = await CreatedAsync(PostAsync(child.Guardian.Client, child, "Segundo aviso."));
        await professional.Client.PostAsync($"/api/v1/alerts/{read}/ack", null);

        // When
        var items = await ListAsync(professional.Client, child);

        // Then
        Assert.Equal([older, read], items.Select(i => i.GetProperty("alertId").GetGuid()));
    }

    [Fact]
    public async Task Given_professional_not_recipient_When_listing_and_acking_Then_alert_hidden_and_404()
    {
        // Given
        var (child, professional) = await ChildWithProfessionalAsync();
        var other = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(child.Id, other.Id, "tudo");
        var alert = await CreatedAsync(PostAsync(child.Guardian.Client, child, Texto, new[] { professional.Id.Value }));

        // When
        var items = await ListAsync(other.Client, child);
        var ack = await other.Client.PostAsync($"/api/v1/alerts/{alert}/ack", null);

        // Then
        Assert.Empty(items);
        Assert.Equal(HttpStatusCode.NotFound, ack.StatusCode);
    }

    [Fact]
    public async Task Given_recipient_without_access_When_posting_Then_400()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var stranger = await UserFactory.Profissional(api);

        // When
        var response = await PostAsync(child.Guardian.Client, child, Texto, new[] { stranger.Id.Value });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Empty(await ListAsync(child.Guardian.Client, child));
        Assert.Empty(await OutboxAsync(stranger));
    }

    [Fact]
    public async Task Given_visitor_When_posting_Then_404()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        await CreatedAsync(PostAsync(child.Guardian.Client, child, Texto));
        var created = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/visit-links", null);
        var link = (await created.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("link").GetString()!;
        var visitor = api.CreateApiClient();
        var opened = await visitor.PostAsJsonAsync(
            $"/api/v1/visit-links/{link[(link.IndexOf("#v=", StringComparison.Ordinal) + 3)..]}/open", new { deviceId = "aparelho-visita" });
        Assert.Equal(HttpStatusCode.NoContent, opened.StatusCode);

        // When
        var post = await PostAsync(visitor, child, Texto);

        // Then (o visitante lê todos os alertas, mas não escreve)
        Assert.Equal(HttpStatusCode.NotFound, post.StatusCode);
        Assert.Single(await ListAsync(visitor, child));
    }

    [Fact]
    public async Task Given_alert_When_notified_Then_notice_has_no_alert_text()
    {
        // Given
        var (child, professional) = await ChildWithProfessionalAsync();

        // When
        await CreatedAsync(PostAsync(child.Guardian.Client, child, Texto));

        // Then
        var notice = Assert.Single(await OutboxAsync(professional));
        Assert.DoesNotContain("caderno", notice, StringComparison.Ordinal);
        Assert.Empty(await OutboxAsync(child.Guardian));
    }
}
