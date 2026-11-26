using System.Net;
using System.Net.Http.Json;
using System.Text;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Downloads;

[Collection(ApiCompartilhada.Name)]
public sealed class DownloadsTests(SanduleakApiFactory api)
{
    private async Task<SentDocument> ReadDocumentAsync()
    {
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        return doc;
    }

    [Fact]
    public async Task Given_guardian_with_step_up_When_downloading_clean_copy_Then_pdf_and_audit_event()
    {
        // Given
        var doc = await ReadDocumentAsync();
        await api.StepUpAsync(doc.Child.Guardian);

        // When
        var response = await doc.Child.Guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}/download");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal("application/pdf", response.Content.Headers.ContentType?.MediaType);
        Assert.Equal(FakeIngestion.CleanPdf, await response.Content.ReadAsByteArrayAsync());
        Assert.Contains("download.copia_limpa:permitido", await api.AuditForTargetAsync(doc.Id));
        Assert.Contains("no-store", response.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
    }

    [Fact]
    public async Task Given_motor_sending_clean_copy_When_downloading_Then_no_database_transaction_held_meanwhile()
    {
        // Given (revisão final, Important 5: a cópia limpa pode ter 50 MB; a busca no motor não segura transação aberta)
        var doc = await ReadDocumentAsync();
        await api.StepUpAsync(doc.Child.Guardian);
        long? openDuringCopy = null;
        api.Ingestion.DuringNextCleanCopy(async () =>
        {
            await using var conn = new Npgsql.NpgsqlConnection(api.Database.AdminConnection);
            await conn.OpenAsync();
            await using var cmd = new Npgsql.NpgsqlCommand(
                "select count(*) from pg_stat_activity where usename = 'sanduleak_app' and state like 'idle in transaction%'", conn);
            openDuringCopy = (long)(await cmd.ExecuteScalarAsync())!;
        });

        // When
        var response = await doc.Child.Guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}/download");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal(0, openDuringCopy);
        Assert.Contains("download.copia_limpa:permitido", await api.AuditForTargetAsync(doc.Id));
        Assert.Contains("crianca.baixar:permitido", await api.AuditAsync(doc.Child.Id));
    }

    [Fact]
    public async Task Given_professional_When_downloading_document_not_sent_by_him_Then_404()
    {
        // Given (Foco 3)
        var doc = await ReadDocumentAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, professional.Id, "tudo");
        await api.StepUpAsync(professional);
        var before = api.Ingestion.CleanCopyCount;

        // When
        var response = await professional.Client.GetAsync($"/api/v1/documents/{doc.Id}/download");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.Equal(before, api.Ingestion.CleanCopyCount);
        Assert.DoesNotContain("download.copia_limpa:permitido", await api.AuditForTargetAsync(doc.Id));
    }

    [Fact]
    public async Task Given_professional_with_step_up_When_downloading_own_document_Then_pdf()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(child.Id, professional.Id, "essencial");
        var doc = await api.SendDocumentAsync(child, professional, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        await api.StepUpAsync(professional);

        // When
        var response = await professional.Client.GetAsync($"/api/v1/documents/{doc.Id}/download");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }

    [Fact]
    public async Task Given_no_step_up_When_downloading_Then_403_and_motor_not_called()
    {
        // Given (Foco 2)
        var doc = await ReadDocumentAsync();
        var before = api.Ingestion.CleanCopyCount;

        // When
        var response = await doc.Child.Guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}/download");

        // Then
        Assert.Equal(HttpStatusCode.Forbidden, response.StatusCode);
        Assert.EndsWith("/codigo_do_dia", await TypeAsync(response), StringComparison.Ordinal);
        Assert.Equal(before, api.Ingestion.CleanCopyCount);
        Assert.DoesNotContain("download.copia_limpa:permitido", await api.AuditForTargetAsync(doc.Id));
    }

    [Fact]
    public async Task Given_channel_just_changed_When_downloading_Then_423_and_motor_not_called()
    {
        // Given (Foco 2: logo após a troca de canal)
        var doc = await ReadDocumentAsync();
        var guardian = doc.Child.Guardian;
        await api.StepUpAsync(guardian);
        await guardian.Client.PostAsJsonAsync("/api/v1/auth/channel", new { canal = "email", novoValor = UserFactory.NewEmail() });
        var before = api.Ingestion.CleanCopyCount;

        // When
        var response = await guardian.Client.GetAsync($"/api/v1/documents/{doc.Id}/download");

        // Then
        Assert.Equal((HttpStatusCode)423, response.StatusCode);
        Assert.EndsWith("/downloads_travados", await TypeAsync(response), StringComparison.Ordinal);
        Assert.Equal(before, api.Ingestion.CleanCopyCount);
        Assert.DoesNotContain("download.copia_limpa:permitido", await api.AuditForTargetAsync(doc.Id));
    }

    private static async Task<string?> TypeAsync(HttpResponseMessage response) =>
        (await response.Content.ReadFromJsonAsync<System.Text.Json.JsonElement>()).GetProperty("type").GetString();

    [Fact]
    public async Task Given_timeline_pdf_When_generated_Then_starts_with_PDF_signature_and_contains_no_exam_value()
    {
        // Given
        var doc = await ReadDocumentAsync();
        var guardian = doc.Child.Guardian;
        await guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });
        await api.StepUpAsync(guardian);

        // When
        var response = await guardian.Client.GetAsync($"/api/v1/children/{doc.Child.Id}/downloads/timeline.pdf");

        // Then
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        Assert.Equal("application/pdf", response.Content.Headers.ContentType?.MediaType);
        var bytes = await response.Content.ReadAsByteArrayAsync();
        Assert.Equal("%PDF-", Encoding.ASCII.GetString(bytes, 0, 5));
        var text = PdfText(bytes);
        Assert.Contains("conferido", text, StringComparison.Ordinal);
        Assert.DoesNotContain("13.2", text, StringComparison.Ordinal);
        Assert.DoesNotContain("13,2", text, StringComparison.Ordinal);
        Assert.DoesNotContain("hemoglobina", text, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("download.linha_do_tempo:permitido", await api.AuditAsync(doc.Child.Id));
    }

    [Fact]
    public async Task Given_essencial_professional_When_downloading_timeline_pdf_Then_only_own_entries()
    {
        // Given (só os próprios: a entrada da família não sai no PDF do profissional)
        var familyDoc = await ReadDocumentAsync();
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(familyDoc.Child.Id, professional.Id, "essencial");
        await api.SendDocumentAsync(familyDoc.Child, professional, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 12.1m)));
        await api.PollAsync();
        await api.StepUpAsync(professional);

        // When
        var bytes = await professional.Client.GetByteArrayAsync($"/api/v1/children/{familyDoc.Child.Id}/downloads/timeline.pdf");

        // Then
        var text = PdfText(bytes);
        Assert.Contains("profissional", text, StringComparison.Ordinal);
        Assert.DoesNotContain("família", text, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Given_long_manual_type_When_downloading_timeline_pdf_Then_every_letter_inside_page()
    {
        // Given (tipo informado com 95 caracteres: a linha passa da largura da página e precisa quebrar)
        var doc = await api.SendDocumentAsync(p => Q.ProntoPages(p, [null]));
        await api.PollAsync();
        var guardian = doc.Child.Guardian;
        await guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/manual",
            new { data = "2026-03-14", tipo = string.Join(' ', Enumerable.Repeat("Receituario", 8)) });
        await api.StepUpAsync(guardian);

        // When
        var bytes = await guardian.Client.GetByteArrayAsync($"/api/v1/children/{doc.Child.Id}/downloads/timeline.pdf");

        // Then
        using var pdf = UglyToad.PdfPig.PdfDocument.Open(bytes);
        foreach (var page in pdf.GetPages())
        {
            Assert.All(page.Letters, l => Assert.True(l.GlyphRectangle.Right <= page.Width - 30, $"letra fora da página: {l.Value}"));
        }

        Assert.Equal(8, PdfText(bytes).Split('\n').Count(w => w.Contains("Receituario", StringComparison.Ordinal)));
    }

    /// <summary>O texto do PDF lido por um leitor de verdade (PdfPig), não pelos bytes.</summary>
    private static string PdfText(byte[] bytes)
    {
        using var pdf = UglyToad.PdfPig.PdfDocument.Open(bytes);
        return string.Join("\n", pdf.GetPages().SelectMany(p => p.GetWords()).Select(w => w.Text));
    }

    [Fact]
    public async Task Given_school_When_downloading_timeline_pdf_Then_404()
    {
        // Given (escola não baixa nada: Baixar é "não" para a escola na matriz)
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var school = await UserFactory.OfKind(api, "escola");
        await new TestData(api.Database).GrantAsync(child.Id, school.Id, "essencial");
        await api.StepUpAsync(school);

        // When
        var response = await school.Client.GetAsync($"/api/v1/children/{child.Id}/downloads/timeline.pdf");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }
}
