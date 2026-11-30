using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Documents;

[Collection(ApiCompartilhada.Name)]
public sealed class ManualEValidacaoTests(SanduleakApiFactory api)
{
    private const string Switch = "Documentos:ExigirValidacaoDocumentoFamilia";

    private static Task<HttpResponseMessage> ManualAsync(HttpClient client, Guid doc, string data = "2026-03-14", string tipo = "Receita") =>
        client.PostAsJsonAsync($"/api/v1/documents/{doc}/manual", new { data, tipo });

    private static Task<HttpResponseMessage> ValidateAsync(HttpClient client, Guid doc) =>
        client.PostAsJsonAsync($"/api/v1/documents/{doc}/validate", new { });

    private async Task<(SentDocument Doc, TestUser Professional)> FamilyDocumentWithProfessionalAsync()
    {
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, professional.Id, "tudo");
        return (doc, professional);
    }

    /// <summary>Liga o interruptor só durante o teste (a coleção roda um teste por vez).</summary>
    private sealed class SwitchOn : IDisposable
    {
        private readonly IConfiguration _config;

        public SwitchOn(SanduleakApiFactory api)
        {
            _config = api.Services.GetRequiredService<IConfiguration>();
            _config[Switch] = "true";
        }

        public void Dispose() => _config[Switch] = "false";
    }

    [Fact]
    public async Task Given_sem_leitura_automatica_When_uploader_posts_manual_Then_timeline_entry_with_date_and_type()
    {
        // Given (nenhuma página lida: o documento fica sem leitura automática)
        var doc = await api.SendDocumentAsync(p => Q.ProntoPages(p, [null]));
        await api.PollAsync();
        var guardian = doc.Child.Guardian.Client;

        // When
        var response = await ManualAsync(guardian, doc.Id);
        var again = await ManualAsync(guardian, doc.Id);

        // Then
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        Assert.Equal(HttpStatusCode.Conflict, again.StatusCode);
        var timeline = await guardian.GetFromJsonAsync<JsonElement>($"/api/v1/children/{doc.Child.Id}/timeline");
        var entry = Assert.Single(timeline.GetProperty("items").EnumerateArray());
        Assert.Equal(("manual", "2026-03-14", "Receita", doc.Id),
            (entry.GetProperty("tipo").GetString(), entry.GetProperty("dataInformada").GetString(),
             entry.GetProperty("tipoInformado").GetString(), entry.GetProperty("documentId").GetGuid()));
    }

    [Fact]
    public async Task Given_two_manual_posts_at_once_When_registering_Then_one_201_one_409_never_500()
    {
        // Given (revisão final, Important 6)
        var doc = await api.SendDocumentAsync(p => Q.ProntoPages(p, [null]));
        await api.PollAsync();

        // When
        var responses = await Task.WhenAll(
            Enumerable.Range(0, 4).Select(_ => ManualAsync(doc.Child.Guardian.Client, doc.Id)));

        // Then
        Assert.Single(responses, r => r.StatusCode == HttpStatusCode.Created);
        Assert.All(responses.Where(r => r.StatusCode != HttpStatusCode.Created), r => Assert.Equal(HttpStatusCode.Conflict, r.StatusCode));
    }

    [Fact]
    public async Task Given_22h_in_Brasilia_When_posting_manual_with_tomorrow_Then_400_and_today_201()
    {
        // Given (às 22h de Brasília o dia em UTC já virou: "amanhã" de Brasília não passa)
        var doc = await api.SendDocumentAsync(p => Q.ProntoPages(p, [null]));
        await api.PollAsync();
        var now = api.Clock.GetUtcNow();
        var next1amUtc = new DateTimeOffset(now.UtcDateTime.Date.AddHours(25), TimeSpan.Zero);
        api.Clock.Advance(next1amUtc - now);
        var today = DateOnly.FromDateTime(api.Clock.GetUtcNow().ToOffset(TimeSpan.FromHours(-3)).DateTime);

        // When
        var tomorrow = await ManualAsync(doc.Child.Guardian.Client, doc.Id, today.AddDays(1).ToString("yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture));
        var ok = await ManualAsync(doc.Child.Guardian.Client, doc.Id, today.ToString("yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture));

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, tomorrow.StatusCode);
        Assert.Equal(HttpStatusCode.Created, ok.StatusCode);
    }

    [Fact]
    public async Task Given_document_with_readings_When_posting_manual_Then_409()
    {
        // Given (Foco 4)
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();

        // When
        var response = await ManualAsync(doc.Child.Guardian.Client, doc.Id);

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
    }

    [Theory]
    [InlineData("14/03/2026", "Receita")]
    [InlineData("2999-01-01", "Receita")]
    [InlineData("2026-03-14", " ")]
    public async Task Given_invalid_date_or_type_When_posting_manual_Then_400(string data, string tipo)
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.ProntoPages(p, [null]));
        await api.PollAsync();

        // When
        var response = await ManualAsync(doc.Child.Guardian.Client, doc.Id, data, tipo);

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Given_other_person_When_posting_manual_Then_404()
    {
        // Given (só quem enviou registra à mão)
        var doc = await api.SendDocumentAsync(p => Q.ProntoPages(p, [null]));
        await api.PollAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, professional.Id, "tudo");

        // When
        var response = await ManualAsync(professional.Client, doc.Id);

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Given_family_document_validated_by_professional_When_professional_confirms_page_Then_201()
    {
        // Given
        var (doc, professional) = await FamilyDocumentWithProfessionalAsync();
        var before = await professional.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        // When
        var validated = await ValidateAsync(professional.Client, doc.Id);
        var confirm = await professional.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        // Then
        Assert.Equal(HttpStatusCode.NotFound, before.StatusCode);
        Assert.Equal(HttpStatusCode.NoContent, validated.StatusCode);
        Assert.Equal(HttpStatusCode.Created, confirm.StatusCode);
        Assert.Contains("documento.validar:permitido", await api.AuditForTargetAsync(doc.Id));
        // revisão final, Critical 1: a confirmação do validador leva o documento a conferido e nasce a entrada "exame"
        Assert.Equal("conferido", (await api.DocumentRowAsync(doc.Id)).Status);
        var timeline = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{doc.Child.Id}/timeline");
        Assert.Equal("exame", Assert.Single(timeline.GetProperty("items").EnumerateArray()).GetProperty("tipo").GetString());
    }

    [Fact]
    public async Task Given_family_decided_reading_When_validating_professional_changes_decision_Then_success_not_500()
    {
        // Given (revisão final, Important 2: família e validador decidem a mesma leitura)
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Confirmar(1, "TGO", "fora_da_faixa_plausivel", "tgo", 31m)));
        await api.PollAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, professional.Id, "tudo");
        var readings = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}/readings");
        var reading = readings.GetProperty("paginas")[0].GetProperty("itens")[0].GetProperty("readingId").GetGuid();
        Assert.Equal(HttpStatusCode.NoContent,
            (await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/readings/{reading}/decision",
                new { decisao = "corrigido", valorCorrigido = 32m, unidadeCorrigida = "U/L" })).StatusCode);
        await ValidateAsync(professional.Client, doc.Id);

        // When
        var byProfessional = await professional.Client.PostAsJsonAsync($"/api/v1/readings/{reading}/decision",
            new { decisao = "corrigido", valorCorrigido = 33m, unidadeCorrigida = "U/L" });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, byProfessional.StatusCode);
    }

    [Fact]
    public async Task Given_professional_document_When_validating_Then_409()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var author = await UserFactory.Profissional(api);
        var other = await UserFactory.Profissional(api);
        var data = new TestData(api.Database);
        await data.GrantAsync(child.Id, author.Id, "tudo");
        await data.GrantAsync(child.Id, other.Id, "tudo");
        var doc = await api.SendDocumentAsync(child, author, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();

        // When
        var response = await ValidateAsync(other.Client, doc.Id);

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
    }

    [Theory]
    [InlineData("responsavel")]
    [InlineData("visitante")]
    public async Task Given_profile_with_curvas_but_not_profissional_tudo_When_validating_Then_404_and_no_event(string perfil)
    {
        // Given (só profissional com nível tudo valida; responsável e visitante passam no filtro e param no handler)
        var (doc, _) = await FamilyDocumentWithProfessionalAsync();
        var client = doc.Child.Guardian.Client;
        if (perfil == "visitante")
        {
            var visitor = await UserFactory.OfKind(api, "visitante");
            await new TestData(api.Database).GrantAsync(doc.Child.Id, visitor.Id, "tudo", "visita");
            client = visitor.Client;
        }

        // When
        var response = await ValidateAsync(client, doc.Id);

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.DoesNotContain("documento.validar:permitido", await api.AuditForTargetAsync(doc.Id));
    }

    [Fact]
    public async Task Given_switch_on_and_family_document_not_validated_When_getting_readings_Then_404()
    {
        // Given
        var (doc, professional) = await FamilyDocumentWithProfessionalAsync();
        using var on = new SwitchOn(api);

        // When
        var hidden = await doc.Child.Guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}/readings");
        var confirmHidden = await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });
        await ValidateAsync(professional.Client, doc.Id);
        var shown = await doc.Child.Guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}/readings");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, hidden.StatusCode);
        Assert.Equal(HttpStatusCode.NotFound, confirmHidden.StatusCode);
        Assert.Equal(HttpStatusCode.OK, shown.StatusCode);
    }
}
