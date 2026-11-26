using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Timeline;

[Collection(ApiCompartilhada.Name)]
public sealed class LinhaDoTempoTests(SanduleakApiFactory api)
{
    private static async Task<(List<JsonElement> Items, string? Next, string Raw)> TimelineAsync(HttpClient client, TestChild child, string? cursor = null)
    {
        var response = await client.GetAsync($"/api/v1/children/{child.Id}/timeline" + (cursor is null ? "" : $"?cursor={cursor}"));
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var raw = await response.Content.ReadAsStringAsync();
        var body = JsonSerializer.Deserialize<JsonElement>(raw);
        var next = body.TryGetProperty("nextCursor", out var n) && n.ValueKind == JsonValueKind.String ? n.GetString() : null;
        return ([.. body.GetProperty("items").EnumerateArray()], next, raw);
    }

    private static bool HasAuthor(JsonElement item) =>
        item.TryGetProperty("autor", out var a) && a.ValueKind != JsonValueKind.Null;

    [Fact]
    public async Task Given_document_conferido_When_getting_timeline_Then_entry_exame_with_author()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var guardian = doc.Child.Guardian;
        var confirm = await guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });
        Assert.Equal(HttpStatusCode.Created, confirm.StatusCode);

        // When
        var (items, next, raw) = await TimelineAsync(guardian.Client, doc.Child);

        // Then
        var item = Assert.Single(items);
        Assert.Equal(("exame", "conferido", doc.Id, guardian.Id.Value),
            (item.GetProperty("tipo").GetString(), item.GetProperty("status").GetString(),
             item.GetProperty("documentId").GetGuid(), item.GetProperty("autor").GetGuid()));
        Assert.Null(next);
        Assert.DoesNotContain("13.2", raw, StringComparison.Ordinal);
        Assert.DoesNotContain("hemoglobina", raw, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Given_document_pending_When_getting_timeline_Then_aguardando_without_values()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();

        // When
        var (items, _, raw) = await TimelineAsync(doc.Child.Guardian.Client, doc.Child);

        // Then
        var item = Assert.Single(items);
        Assert.Equal(("documento", "aguardando", doc.Id),
            (item.GetProperty("tipo").GetString(), item.GetProperty("status").GetString(), item.GetProperty("documentId").GetGuid()));
        Assert.True(item.TryGetProperty("data", out _));
        Assert.False(HasAuthor(item));
        Assert.DoesNotContain("13.2", raw, StringComparison.Ordinal);
        Assert.DoesNotContain("hemoglobina", raw, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Given_professional_essencial_When_getting_timeline_Then_only_own_entries()
    {
        // Given
        var family = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(family.Child.Id, professional.Id, "essencial");
        var own = await api.SendDocumentAsync(family.Child, professional, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 12.1m)));
        await api.PollAsync();
        await family.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{family.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        // When
        var (mine, _, _) = await TimelineAsync(professional.Client, family.Child);
        var (all, _, _) = await TimelineAsync(family.Child.Guardian.Client, family.Child);

        // Then
        Assert.Equal(own.Id, Assert.Single(mine).GetProperty("documentId").GetGuid());
        Assert.Equal(2, all.Count);
    }

    [Fact]
    public async Task Given_more_than_page_size_When_paging_Then_cursor_returns_rest_without_repeats()
    {
        // Given (51 documentos fictícios direto no banco, vários no mesmo instante para exercitar o desempate)
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        await new TestData(api.Database).ExecAsync("""
            insert into documents.documents (id, child_id, uploaded_by, source, status, ingestion_protocol, module_state,
                                             created_at, updated_at)
            select gen_random_uuid(), @c, @u, 'familia', 'aguardando_conferencia', gen_random_uuid()::text, 'pronto',
                   now() - make_interval(secs => i / 3), now()
            from generate_series(1, 51) i
            """, ("c", child.Id.Value), ("u", child.Guardian.Id.Value));

        // When
        var (first, cursor, _) = await TimelineAsync(child.Guardian.Client, child);
        var (rest, end, _) = await TimelineAsync(child.Guardian.Client, child, cursor);

        // Then
        Assert.Equal(50, first.Count);
        Assert.NotNull(cursor);
        Assert.Single(rest);
        Assert.Null(end);
        Assert.Equal(51, first.Concat(rest).Select(i => i.GetProperty("documentId").GetGuid()).Distinct().Count());
        var dates = first.Concat(rest).Select(i => i.GetProperty("data").GetDateTimeOffset()).ToList();
        Assert.Equal(dates.OrderByDescending(d => d), dates);
    }

    [Fact]
    public async Task Given_professional_without_access_When_getting_timeline_Then_404()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var stranger = await UserFactory.Profissional(api);

        // When
        var response = await stranger.Client.GetAsync($"/api/v1/children/{child.Id}/timeline");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }
}
