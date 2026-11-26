using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Audit;

[Collection(ApiCompartilhada.Name)]
public sealed class ConsultarRegistroTests(SanduleakApiFactory api)
{
    private async Task<(TestChild Child, TestUser Professional)> ChildWithProfessionalAsync()
    {
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(child.Id, professional.Id, "tudo");
        return (child, professional);
    }

    private static async Task<(List<JsonElement> Items, string? Next)> AuditAsync(HttpClient client, TestChild child, string? cursor = null)
    {
        var body = await client.GetFromJsonAsync<JsonElement>(
            $"/api/v1/children/{child.Id}/audit" + (cursor is null ? "" : $"?cursor={cursor}"));
        var next = body.TryGetProperty("nextCursor", out var n) && n.ValueKind == JsonValueKind.String ? n.GetString() : null;
        return ([.. body.GetProperty("items").EnumerateArray()], next);
    }

    // Evento de comando local (aprovação do vínculo) não tem ator.
    private static (Guid? Quem, string Acao, string Resultado) Row(JsonElement item) =>
        (item.GetProperty("quem").ValueKind == JsonValueKind.Null ? null : item.GetProperty("quem").GetGuid(),
         item.GetProperty("acao").GetString()!, item.GetProperty("resultado").GetString()!);

    private static List<long> Seqs(IEnumerable<JsonElement> items) => [.. items.Select(i => i.GetProperty("seq").GetInt64())];

    private async Task<long> FirstAccessNoticesAsync(UserId guardian)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(
            "select count(*) from notify.outbox where user_id = @u and template = 'primeiro_acesso'", conn);
        cmd.Parameters.AddWithValue("u", guardian.Value);
        return (long)(await cmd.ExecuteScalarAsync())!;
    }

    [Fact]
    public async Task Given_guardian_When_getting_audit_Then_sees_all_events_of_child()
    {
        // Given
        var (child, professional) = await ChildWithProfessionalAsync();
        var stranger = await UserFactory.Profissional(api);
        await professional.Client.GetAsync($"/api/v1/children/{child.Id}/exams");
        await stranger.Client.GetAsync($"/api/v1/children/{child.Id}/exams");

        // When
        var (items, _) = await AuditAsync(child.Guardian.Client, child);

        // Then
        var rows = items.Select(Row).ToList();
        Assert.Contains(((Guid?)professional.Id.Value, "crianca.curvas_de_exame", "permitido"), rows);
        Assert.Contains(((Guid?)stranger.Id.Value, "crianca.curvas_de_exame", "negado"), rows);
        Assert.All(items, i => Assert.True(i.TryGetProperty("quando", out _)));
        Assert.Equal(Seqs(items).OrderByDescending(s => s), Seqs(items));
    }

    [Fact]
    public async Task Given_professional_When_getting_audit_Then_only_own_events()
    {
        // Given
        var (child, professional) = await ChildWithProfessionalAsync();
        await child.Guardian.Client.GetAsync($"/api/v1/children/{child.Id}/exams");
        await professional.Client.GetAsync($"/api/v1/children/{child.Id}/exams");

        // When
        var (items, _) = await AuditAsync(professional.Client, child);

        // Then
        Assert.NotEmpty(items);
        Assert.All(items, i => Assert.Equal(professional.Id.Value, i.GetProperty("quem").GetGuid()));
    }

    [Fact]
    public async Task Given_first_read_by_professional_When_done_Then_one_notice_to_each_guardian_and_none_on_second_read()
    {
        // Given (dois responsáveis aprovados; o segundo entra direto no banco)
        var (child, professional) = await ChildWithProfessionalAsync();
        var data = new TestData(api.Database);
        var second = await data.UserAsync("responsavel");
        await data.ExecAsync("""
            insert into children.guardians (child_id, user_id, proof_result, created_at) values (@c, @u, 'aprovado', now())
            """, ("c", child.Id.Value), ("u", second.Value));
        var before = await FirstAccessNoticesAsync(child.Guardian.Id);

        // When
        var first = await professional.Client.GetAsync($"/api/v1/children/{child.Id}/exams");
        var afterFirst = (await FirstAccessNoticesAsync(child.Guardian.Id), await FirstAccessNoticesAsync(second));
        await professional.Client.GetAsync($"/api/v1/children/{child.Id}/about");

        // Then
        Assert.Equal(HttpStatusCode.OK, first.StatusCode);
        Assert.Equal(0, before);
        Assert.Equal((1L, 1L), afterFirst);
        Assert.Equal((1L, 1L), (await FirstAccessNoticesAsync(child.Guardian.Id), await FirstAccessNoticesAsync(second)));
    }

    [Fact]
    public async Task Given_more_events_than_page_size_When_paging_Then_cursor_returns_rest_without_repeats()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        for (var i = 0; i < 55; i++)
        {
            await child.Guardian.Client.GetAsync($"/api/v1/children/{child.Id}/about");
        }

        // When
        var (first, cursor) = await AuditAsync(child.Guardian.Client, child);
        var (rest, _) = await AuditAsync(child.Guardian.Client, child, cursor);

        // Then
        Assert.Equal(50, first.Count);
        Assert.NotNull(cursor);
        Assert.NotEmpty(rest);
        var all = Seqs(first.Concat(rest));
        Assert.Equal(all.OrderByDescending(s => s), all);
        Assert.Equal(all.Count, all.Distinct().Count());
        Assert.True(all.Count >= 55);
    }
}
