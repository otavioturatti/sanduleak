using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.Core.Modules.Documents;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Documents;

[Collection(ApiCompartilhada.Name)]
public sealed class NaoConfirmadoTests(SanduleakApiFactory api)
{
    private const string Marked = "documento.nao_confirmado:permitido";

    /// <summary>Profissional envia um laudo, o motor devolve pronto e a família revoga o acesso dele há tanto tempo.</summary>
    private async Task<(SentDocument Doc, TestUser Professional)> RevokedAuthorAsync(TimeSpan ago)
    {
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        var data = new TestData(api.Database);
        var grant = await data.GrantAsync(child.Id, professional.Id, "tudo");
        var doc = await api.SendDocumentAsync(child, professional, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        await data.ExecAsync("update access.grants set revoked_at = @at where id = @id",
            ("at", api.Clock.GetUtcNow() - ago), ("id", grant.Value));
        return (doc, professional);
    }

    private Task<int> RunJobAsync() =>
        new RevokedAuthors(api.Database.CreateWorkerContext, api.Clock).MarkUnconfirmedAsync(CancellationToken.None);

    private async Task<int> MarkEventsAsync(SentDocument doc) =>
        (await api.AuditForTargetAsync(doc.Id)).Count(e => e == Marked);

    [Fact]
    public async Task Given_author_revoked_8_days_ago_When_job_runs_twice_Then_document_nao_confirmado_with_one_event()
    {
        // Given
        var (doc, _) = await RevokedAuthorAsync(TimeSpan.FromDays(8));
        var family = await api.SendDocumentAsync(doc.Child, doc.Child.Guardian, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 12.1m)));
        await api.PollAsync();

        // When
        await RunJobAsync();
        await RunJobAsync();

        // Then
        Assert.Equal("nao_confirmado", (await api.DocumentRowAsync(doc.Id)).Status);
        Assert.Equal(1, await MarkEventsAsync(doc));
        Assert.Equal("aguardando_conferencia", (await api.DocumentRowAsync(family.Id)).Status);
    }

    [Fact]
    public async Task Given_document_nao_confirmado_When_author_confirms_or_decides_Then_404_and_nothing_changes()
    {
        // Given
        var (doc, professional) = await RevokedAuthorAsync(TimeSpan.FromDays(8));
        var readings = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}/readings");
        var reading = readings.GetProperty("paginas")[0].GetProperty("itens")[0].GetProperty("readingId").GetGuid();
        await RunJobAsync();

        // When
        var confirm = await professional.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });
        var decide = await professional.Client.PostAsJsonAsync($"/api/v1/readings/{reading}/decision", new { decisao = "certo" });

        // Then
        Assert.Equal(HttpStatusCode.NotFound, confirm.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, decide.StatusCode);
        Assert.Equal("nao_confirmado", (await api.DocumentRowAsync(doc.Id)).Status);
    }

    [Fact]
    public async Task Given_author_revoked_exactly_7_days_ago_When_job_runs_Then_still_aguardando_conferencia()
    {
        // Given
        var (doc, _) = await RevokedAuthorAsync(TimeSpan.FromDays(7));

        // When
        await RunJobAsync();

        // Then
        Assert.Equal("aguardando_conferencia", (await api.DocumentRowAsync(doc.Id)).Status);
        Assert.Equal(0, await MarkEventsAsync(doc));
    }

    [Fact]
    public async Task Given_author_revoked_8_days_ago_with_new_active_grant_When_job_runs_Then_not_marked()
    {
        // Given
        var (doc, professional) = await RevokedAuthorAsync(TimeSpan.FromDays(8));
        await new TestData(api.Database).GrantAsync(doc.Child.Id, professional.Id, "essencial");

        // When
        await RunJobAsync();

        // Then
        Assert.Equal("aguardando_conferencia", (await api.DocumentRowAsync(doc.Id)).Status);
        Assert.Equal(0, await MarkEventsAsync(doc));
    }

    [Fact]
    public async Task Given_old_revocation_and_latest_revoked_1_day_ago_When_job_runs_Then_not_marked()
    {
        // Given (revisão final, Important 4: o prazo conta da última perda de acesso, não da mais antiga)
        var (doc, professional) = await RevokedAuthorAsync(TimeSpan.FromDays(1));
        await new TestData(api.Database).ExecAsync("""
            insert into access.grants (id, child_id, grantee_id, level, kind, granted_by, granted_at, revoked_at)
            values (gen_random_uuid(), @c, @u, 'tudo', 'convite', @u, @at - interval '60 days', @at - interval '30 days')
            """, ("c", doc.Child.Id.Value), ("u", professional.Id.Value), ("at", api.Clock.GetUtcNow()));

        // When
        await RunJobAsync();

        // Then
        Assert.Equal("aguardando_conferencia", (await api.DocumentRowAsync(doc.Id)).Status);
    }

    [Fact]
    public async Task Given_author_grant_expired_8_days_ago_When_job_runs_Then_document_nao_confirmado()
    {
        // Given (revisão final, Important 5: acesso vencido pela data, como o link de visita de 24 h, também fecha o prazo)
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        var data = new TestData(api.Database);
        var grant = await data.GrantAsync(child.Id, professional.Id, "tudo");
        var doc = await api.SendDocumentAsync(child, professional, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        await data.ExecAsync("update access.grants set expires_at = @at where id = @id",
            ("at", api.Clock.GetUtcNow().AddDays(-8)), ("id", grant.Value));

        // When
        await RunJobAsync();

        // Then
        Assert.Equal("nao_confirmado", (await api.DocumentRowAsync(doc.Id)).Status);
    }

    [Fact]
    public async Task Given_author_revoked_6_days_ago_When_confirming_Then_201()
    {
        // Given
        var (doc, professional) = await RevokedAuthorAsync(TimeSpan.FromDays(6));
        await RunJobAsync();

        // When
        var confirm = await professional.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        // Then
        Assert.Equal(HttpStatusCode.Created, confirm.StatusCode);
        Assert.Equal("conferido", (await api.DocumentRowAsync(doc.Id)).Status);
    }
}
