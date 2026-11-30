using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Exams;

/// <summary>GET /children/{childId}/exams/series: vários exames numa chamada só, uma única linha de trilha.</summary>
[Collection(ApiCompartilhada.Name)]
public sealed class SeriesDoExameTests(SanduleakApiFactory api)
{
    private async Task<TestChild> ChildWithTwoExamsAsync()
    {
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var doc = await api.SendDocumentAsync(child, child.Guardian,
            p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m, "g/dL")));
        await api.PollAsync();
        await child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });
        var doc2 = await api.SendDocumentAsync(child, child.Guardian,
            p => Q.Pronto(p, Q.Aceitar(1, "glicose_jejum", 90m, "mg/dL")));
        await api.PollAsync();
        await child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc2.Id}/pages/1/confirm", new { dataColeta = (string?)null });
        return child;
    }

    [Fact]
    public async Task Given_two_exams_When_getting_all_series_Then_both_come_back_with_author_in_one_call()
    {
        // Given
        var child = await ChildWithTwoExamsAsync();

        // When
        var body = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/exams/series");

        // Then
        var series = body.GetProperty("series").EnumerateArray().ToList();
        Assert.Equal(["glicose_jejum", "hemoglobina"], series.Select(s => s.GetProperty("exameId").GetString()).Order());
        var hemoglobina = series.Single(s => s.GetProperty("exameId").GetString() == "hemoglobina");
        var ponto = Assert.Single(hemoglobina.GetProperty("pontos").EnumerateArray());
        Assert.Equal(child.Guardian.Id.Value, ponto.GetProperty("enviadoPor").GetGuid());
    }

    [Fact]
    public async Task Given_two_exams_When_getting_series_filtered_by_code_Then_only_that_one_comes_back()
    {
        // Given
        var child = await ChildWithTwoExamsAsync();

        // When
        var body = await child.Guardian.Client.GetFromJsonAsync<JsonElement>(
            $"/api/v1/children/{child.Id}/exams/series?codes=glicose_jejum");

        // Then
        var series = Assert.Single(body.GetProperty("series").EnumerateArray());
        Assert.Equal("glicose_jejum", series.GetProperty("exameId").GetString());
    }

    [Fact]
    public async Task Given_two_exams_When_getting_all_series_in_one_call_Then_only_one_audit_line_is_written()
    {
        // Given (o ganho do agregador: uma linha de trilha, não uma por exame)
        var child = await ChildWithTwoExamsAsync();
        var before = (await api.AuditAsync(child.Id)).Count(e => e.StartsWith("crianca.curvas_de_exame", StringComparison.Ordinal));

        // When
        await child.Guardian.Client.GetAsync($"/api/v1/children/{child.Id}/exams/series");

        // Then
        var after = (await api.AuditAsync(child.Id)).Count(e => e.StartsWith("crianca.curvas_de_exame", StringComparison.Ordinal));
        Assert.Equal(1, after - before);
    }

    [Fact]
    public async Task Given_stranger_When_calling_aggregated_series_Then_404()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var stranger = await UserFactory.Profissional(api);

        // When
        var response = await stranger.Client.GetAsync($"/api/v1/children/{child.Id}/exams/series");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }
}
