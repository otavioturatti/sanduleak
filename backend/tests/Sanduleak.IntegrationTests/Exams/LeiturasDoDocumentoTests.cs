using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Exams;

/// <summary>GET /documents/{documentId}/readings: quem vê as leituras de um documento e o que elas dizem para a conferência.</summary>
[Collection(ApiCompartilhada.Name)]
public sealed class LeiturasDoDocumentoTests(SanduleakApiFactory api)
{
    /// <summary>
    /// Profissional que enviou um laudo já lido e não tem "curvas de exame": nível essencial, ou revogado depois da
    /// leitura (D69: tinha nível tudo ao enviar).
    /// </summary>
    private async Task<(TestChild Child, TestUser Author, SentDocument Doc)> AuthorWithoutCurvesAsync(string profile, params IngestionItem[] items)
    {
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var author = await UserFactory.Profissional(api);
        var data = new TestData(api.Database);
        var grant = await data.GrantAsync(child.Id, author.Id, profile == "essencial" ? "essencial" : "tudo");
        var doc = await api.SendDocumentAsync(child, author, p => Q.Pronto(p, items));
        await api.PollAsync();
        if (profile == "revogado")
        {
            await data.RevokeAsync(grant);
        }

        return (child, author, doc);
    }

    /// <summary>O status, a conferência do nome e os itens de todas as páginas (nenhum item quando a rota nega).</summary>
    private static async Task<(HttpStatusCode Status, bool? NomeConfere, List<JsonElement> Items)> ReadingsAsync(TestUser user, Guid document)
    {
        var response = await user.Client.GetAsync($"/api/v1/documents/{document}/readings");
        if (!response.IsSuccessStatusCode)
        {
            return (response.StatusCode, null, []);
        }

        var body = await response.Content.ReadFromJsonAsync<JsonElement>();
        var name = body.GetProperty("nomeConfere");
        return (response.StatusCode, name.ValueKind == JsonValueKind.Null ? null : name.GetBoolean(),
            [.. body.GetProperty("paginas").EnumerateArray().SelectMany(p => p.GetProperty("itens").EnumerateArray())]);
    }

    [Theory]
    [InlineData("essencial")]
    [InlineData("revogado")]
    public async Task Given_author_without_exam_curves_and_item_in_doubt_When_reading_deciding_and_confirming_Then_readings_200_and_values_saved(string profile)
    {
        // Given (achado R2-2: o id do item em dúvida só vem nas leituras; sem elas a página ficava em 409 para sempre)
        var (child, author, doc) = await AuthorWithoutCurvesAsync(profile,
            Q.Aceitar(1, "hemoglobina", 13.2m), Q.Confirmar(2, "TGO", "fora_da_faixa_plausivel", "tgo", 31m));

        // When: abre as leituras, decide o item em dúvida pelo id que veio nelas e confirma a página.
        var (status, nomeConfere, items) = await ReadingsAsync(author, doc.Id);
        var doubt = items.Where(i => i.GetProperty("situacao").GetString() == "confirmar")
            .Select(i => i.GetProperty("readingId").GetGuid()).SingleOrDefault();
        var decision = await author.Client.PostAsJsonAsync(
            $"/api/v1/readings/{doubt}/decision", new { decisao = "corrigido", valorCorrigido = 33m, unidadeCorrigida = "U/L" });
        var confirm = await author.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        // Then: o revogado não vê mais a criança, então o nome não tem com o que conferir.
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Equal(2, items.Count);
        Assert.Equal(profile == "essencial" ? true : null, nomeConfere);
        Assert.Equal((HttpStatusCode.NoContent, HttpStatusCode.Created), (decision.StatusCode, confirm.StatusCode));
        Assert.Equal([("hemoglobina", 13.2m), ("tgo", 33m)], await ResultsAsync(doc.Id));
        Assert.Contains("crianca.leituras_do_documento:permitido", await EventsAsync(child.Id, author.Id));
    }

    [Fact]
    public async Task Given_essential_professional_When_reading_document_sent_by_other_person_Then_404_and_no_reading_recorded()
    {
        // Given (o essencial continua sem as leituras dos documentos dos outros)
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, professional.Id, "essencial");

        // When
        var (status, _, items) = await ReadingsAsync(professional, doc.Id);

        // Then
        Assert.Equal(HttpStatusCode.NotFound, status);
        Assert.Empty(items);
        Assert.DoesNotContain("crianca.leituras_do_documento:permitido", await EventsAsync(doc.Child.Id, professional.Id));
    }

    [Fact]
    public async Task Given_item_the_module_did_not_convert_When_reading_and_correcting_Then_unidade_padrao_is_the_unit_saved()
    {
        // Given (achado R4-1: glicose lida em mmol/L sem conversão; no catálogo a unidade padrão é mg/dL)
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.SemConversao(1, "glicose_jejum", 5.2m, "mmol/L")));
        await api.PollAsync();
        var guardian = doc.Child.Guardian;

        // When: a tela lê as leituras e a pessoa corrige com o número na unidade que a tela mostrou.
        var (_, _, items) = await ReadingsAsync(guardian, doc.Id);
        var item = Assert.Single(items);
        var decision = await guardian.Client.PostAsJsonAsync($"/api/v1/readings/{item.GetProperty("readingId").GetGuid()}/decision",
            new { decisao = "corrigido", valorCorrigido = 94m, unidadeCorrigida = "mg/dL" });
        var confirm = await guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        // Then: a leitura diz a unidade do laudo e a unidade em que a correção entra; foi nela que entrou.
        Assert.Equal(("mmol/L", "mg/dL"), (item.GetProperty("unidade").GetString(), item.GetProperty("unidadePadrao").GetString()));
        Assert.Equal(JsonValueKind.Null, item.GetProperty("valorPadrao").ValueKind);
        Assert.Equal((HttpStatusCode.NoContent, HttpStatusCode.Created), (decision.StatusCode, confirm.StatusCode));
        Assert.Equal((94m, "mg/dL"), Assert.Single(await ResultUnitsAsync(doc.Id)));
    }

    private async Task<List<(decimal Value, string? Unit)>> ResultUnitsAsync(Guid document)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select value, unit from exams.results where document_id = @d", conn);
        cmd.Parameters.AddWithValue("d", document);
        var rows = new List<(decimal, string?)>();
        await using var r = await cmd.ExecuteReaderAsync();
        while (await r.ReadAsync())
        {
            rows.Add((r.GetDecimal(0), r.IsDBNull(1) ? null : r.GetString(1)));
        }

        return rows;
    }

    private async Task<List<(string Code, decimal Value)>> ResultsAsync(Guid document)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select exam_code, value from exams.results where document_id = @d order by exam_code", conn);
        cmd.Parameters.AddWithValue("d", document);
        var rows = new List<(string, decimal)>();
        await using var r = await cmd.ExecuteReaderAsync();
        while (await r.ReadAsync())
        {
            rows.Add((r.GetString(0), r.GetDecimal(1)));
        }

        return rows;
    }

    /// <summary>Os eventos (ação:resultado) de uma pessoa na cadeia da criança.</summary>
    private async Task<List<string>> EventsAsync(ChildId child, UserId actor)
    {
        await using var conn = new NpgsqlConnection(api.Database.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(
            "select action || ':' || result from audit.events where child = @c and actor = @u order by seq", conn);
        cmd.Parameters.AddWithValue("c", child.Value);
        cmd.Parameters.AddWithValue("u", actor.Value);
        var events = new List<string>();
        await using var r = await cmd.ExecuteReaderAsync();
        while (await r.ReadAsync())
        {
            events.Add(r.GetString(0));
        }

        return events;
    }
}
