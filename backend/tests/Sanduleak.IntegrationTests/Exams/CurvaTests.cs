using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Exams;

[Collection(ApiCompartilhada.Name)]
public sealed class CurvaTests(SanduleakApiFactory api)
{
    private async Task ConfirmedAsync(TestChild child, string exam, decimal value, string unit, DateOnly collected, string? lab = "Laboratório Aurora")
    {
        var doc = await api.SendDocumentAsync(child, child.Guardian, p => Q.Pronto(p, Q.Aceitar(1, exam, value, unit)) is var q
            ? q with { Documento = q.Documento! with { Laboratorio = lab, DataColeta = new(collected, "aceitar", []) } }
            : q);
        await api.PollAsync();
        (await child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null }))
            .EnsureSuccessStatusCode();
    }

    [Fact]
    public async Task Given_three_confirmed_results_When_getting_series_Then_points_in_collected_order_with_lab_and_reference_text()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        await ConfirmedAsync(child, "hemoglobina", 12.9m, "g/dL", new DateOnly(2026, 5, 2));
        await ConfirmedAsync(child, "hemoglobina", 13.2m, "g/dL", new DateOnly(2026, 1, 10), lab: "Laboratório Boreal");
        await ConfirmedAsync(child, "hemoglobina", 13.05m, "g/dL", new DateOnly(2026, 3, 14));

        // When
        var body = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/exams/hemoglobina/series");

        // Then
        Assert.Equal(("Hemoglobina", "g/dL", 1), (body.GetProperty("nome").GetString(), body.GetProperty("unidade").GetString(),
            body.GetProperty("casasDecimais").GetInt32()));
        var points = body.GetProperty("pontos").EnumerateArray().ToList();
        Assert.Equal(["2026-01-10", "2026-03-14", "2026-05-02"], points.Select(p => p.GetProperty("dataColeta").GetString()));
        Assert.Equal([13.2m, 13.1m, 12.9m], points.Select(p => p.GetProperty("valor").GetDecimal()));
        Assert.Equal("Laboratório Boreal", points[0].GetProperty("laboratorio").GetString());
        Assert.Equal("11,5 a 15,5", points[0].GetProperty("referencia").GetString());
    }

    [Fact]
    public async Task Given_result_superseded_When_getting_series_Then_only_newest_appears()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        await ConfirmedAsync(child, "glicose_jejum", 88m, "mg/dL", new DateOnly(2026, 2, 1));
        await new TestData(api.Database).ExecAsync("""
            insert into exams.results (id, child_id, exam_code, value, unit, ref_text, collected_at, lab_name, document_id,
                                       reading_id, confirmed_by, confirmed_at, versions, supersedes_id)
            select @id, child_id, exam_code, 91, unit, ref_text, collected_at, lab_name, document_id, reading_id, confirmed_by,
                   now(), versions, id
            from exams.results where child_id = @c
            """, ("id", Guid.CreateVersion7()), ("c", child.Id.Value));

        // When
        var body = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/exams/glicose_jejum/series");

        // Then
        Assert.Equal(91m, Assert.Single(body.GetProperty("pontos").EnumerateArray()).GetProperty("valor").GetDecimal());
    }

    [Fact]
    public async Task Given_confirmed_and_unconfirmed_documents_When_getting_exams_Then_only_confirmed_with_last_value()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        await ConfirmedAsync(child, "hemoglobina", 13.2m, "g/dL", new DateOnly(2026, 3, 14));
        await api.SendDocumentAsync(child, child.Guardian, p => Q.Pronto(p, Q.Aceitar(1, "glicose_jejum", 90m, "mg/dL")));
        await api.PollAsync();

        // When
        var body = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/exams");

        // Then
        var item = Assert.Single(body.GetProperty("items").EnumerateArray());
        Assert.Equal(("hemoglobina", "hematologia", 13.2m), (item.GetProperty("exameId").GetString(),
            item.GetProperty("grupo").GetString(), item.GetProperty("ultimo").GetProperty("valor").GetDecimal()));
    }

    [Fact]
    public async Task Given_two_collections_When_getting_exams_Then_pontos_and_coletas_embedded_without_extra_call()
    {
        // Given (o gráfico pequeno não pede uma série por exame)
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        await ConfirmedAsync(child, "hemoglobina", 12.9m, "g/dL", new DateOnly(2026, 1, 10));
        await ConfirmedAsync(child, "hemoglobina", 13.2m, "g/dL", new DateOnly(2026, 3, 14));

        // When
        var body = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/exams");

        // Then
        var item = Assert.Single(body.GetProperty("items").EnumerateArray());
        Assert.Equal(2, item.GetProperty("coletas").GetInt32());
        var pontos = item.GetProperty("pontos").EnumerateArray().ToList();
        Assert.Equal(["2026-01-10", "2026-03-14"], pontos.Select(p => p.GetProperty("dataColeta").GetString()));
        Assert.Equal([12.9m, 13.2m], pontos.Select(p => p.GetProperty("valor").GetDecimal()));
    }

    [Fact]
    public async Task Given_school_user_with_grant_tudo_When_getting_exams_Then_404()
    {
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var school = await UserFactory.OfKind(api, "escola");
        await new TestData(api.Database).GrantAsync(child.Id, school.Id, "tudo");

        var response = await school.Client.GetAsync($"/api/v1/children/{child.Id}/exams");

        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Given_app_role_as_school_When_selecting_results_by_hand_Then_zero_rows()
    {
        // Given: segunda barreira, SQL escrito à mão como a escola, sem passar pela API.
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        await ConfirmedAsync(child, "hemoglobina", 13.2m, "g/dL", new DateOnly(2026, 3, 14));
        var school = await UserFactory.OfKind(api, "escola");
        await new TestData(api.Database).GrantAsync(child.Id, school.Id, "tudo");
        await using var ctx = api.Database.CreateAppContext(school.Id);
        await using var tx = await ctx.Database.BeginTransactionAsync();

        // When
        var count = await ctx.Database
            .SqlQueryRaw<long>("select count(*) as \"Value\" from exams.results where child_id = {0}", child.Id.Value)
            .SingleAsync();

        // Then
        Assert.Equal(0, count);
    }
}
