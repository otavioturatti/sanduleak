using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Exams;

[Collection(ApiCompartilhada.Name)]
public sealed class ConfirmarPaginaTests(SanduleakApiFactory api)
{
    private async Task<(SentDocument Doc, List<JsonElement> Items)> ReadyAsync(params IReadOnlyList<Sanduleak.Core.Modules.Ingestion.Contracts.IngestionItem>?[] pages)
    {
        var doc = await api.SendDocumentAsync(p => Q.ProntoPages(p, pages));
        await api.PollAsync();
        var body = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}/readings");
        var items = body.GetProperty("paginas").EnumerateArray().SelectMany(p => p.GetProperty("itens").EnumerateArray()).ToList();
        return (doc, items);
    }

    private static Task<HttpResponseMessage> DecideAsync(
        HttpClient client, JsonElement item, string decisao, decimal? valor = null, string? unidade = null) =>
        client.PostAsJsonAsync($"/api/v1/readings/{item.GetProperty("readingId").GetGuid()}/decision",
            new { decisao, valorCorrigido = valor, unidadeCorrigida = unidade });

    private static Task<HttpResponseMessage> ConfirmAsync(SentDocument doc, int page = 1, string? dataColeta = null) =>
        doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/{page}/confirm", new { dataColeta });

    [Fact]
    public async Task Given_page_with_only_aceitar_items_When_confirming_Then_results_inserted_with_std_value_unit_versions_and_author()
    {
        // Given
        var (doc, _) = await ReadyAsync([Q.Aceitar(1, "hemoglobina", 13.2m)]);

        // When
        var response = await ConfirmAsync(doc);

        // Then
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        var result = Assert.Single(await ResultsAsync(doc));
        Assert.Equal(("hemoglobina", 13.2m, "g/dL", "11,5 a 15,5", "Laboratório Aurora", new DateTime(2026, 3, 14)),
            (result.Code, result.Value, result.Unit, result.Ref, result.Lab, result.Collected));
        Assert.Equal(doc.Child.Guardian.Id.Value, result.Author);
        Assert.Contains("Qwen", result.Versions, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Given_confirmar_item_without_decision_When_confirming_Then_409_and_no_results()
    {
        var (doc, _) = await ReadyAsync([Q.Aceitar(1, "hemoglobina", 13.2m), Q.Confirmar(2, "TGO", "fora_da_faixa_plausivel", "tgo", 31m)]);

        var response = await ConfirmAsync(doc);

        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        Assert.Empty(await ResultsAsync(doc));
    }

    [Fact]
    public async Task Given_confirmar_item_corrected_When_confirming_Then_corrected_value_in_results()
    {
        var (doc, items) = await ReadyAsync([Q.Confirmar(1, "TGO", "fora_da_faixa_plausivel", "tgo", 31m)]);
        await DecideAsync(doc.Child.Guardian.Client, items[0], "corrigido", 33m, "U/L");

        var response = await ConfirmAsync(doc);

        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        Assert.Equal((33m, "U/L"), Assert.Single(await ResultsAsync(doc)) is var r ? (r.Value, r.Unit) : default);
    }

    [Fact]
    public async Task Given_item_decided_nao_e_exame_When_confirming_Then_item_not_in_results()
    {
        var (doc, items) = await ReadyAsync([Q.Aceitar(1, "hemoglobina", 13.2m), Q.Confirmar(2, "Observação", "valor_sem_nome")]);
        await DecideAsync(doc.Child.Guardian.Client, items[1], "nao_e_exame");

        await ConfirmAsync(doc);

        Assert.Equal("hemoglobina", Assert.Single(await ResultsAsync(doc)).Code);
    }

    [Fact]
    public async Task Given_corrigido_without_value_When_deciding_Then_400()
    {
        var (doc, items) = await ReadyAsync([Q.Confirmar(1, "TGO", "fora_da_faixa_plausivel", "tgo", 31m)]);

        var response = await DecideAsync(doc.Child.Guardian.Client, items[0], "corrigido");

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Given_page_already_confirmed_When_confirming_again_Then_409_and_results_count_unchanged()
    {
        // Given
        var (doc, _) = await ReadyAsync([Q.Aceitar(1, "hemoglobina", 13.2m)]);
        await ConfirmAsync(doc);

        // When
        var again = await ConfirmAsync(doc);

        // Then
        Assert.Equal(HttpStatusCode.Conflict, again.StatusCode);
        Assert.Single(await ResultsAsync(doc));
    }

    [Fact]
    public async Task Given_double_click_When_confirming_in_parallel_Then_one_201_one_409_and_no_duplicate()
    {
        var (doc, _) = await ReadyAsync([Q.Aceitar(1, "hemoglobina", 13.2m)]);

        var responses = await Task.WhenAll(ConfirmAsync(doc), ConfirmAsync(doc));

        Assert.Equal([HttpStatusCode.Created, HttpStatusCode.Conflict], responses.Select(r => r.StatusCode).Order());
        Assert.Single(await ResultsAsync(doc));
    }

    [Fact]
    public async Task Given_page_already_confirmed_When_deciding_reading_Then_409_and_results_unchanged()
    {
        // Given
        var (doc, items) = await ReadyAsync([Q.Aceitar(1, "hemoglobina", 13.2m)]);
        await ConfirmAsync(doc);
        var before = await ResultsAsync(doc);

        // When
        var response = await DecideAsync(doc.Child.Guardian.Client, items[0], "nao_e_exame");

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        Assert.Equal(before, await ResultsAsync(doc));
        var readings = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}/readings");
        var item = readings.GetProperty("paginas")[0].GetProperty("itens")[0];
        Assert.True(!item.TryGetProperty("decisao", out var d) || d.ValueKind == JsonValueKind.Null);
    }

    [Fact]
    public async Task Given_author_professional_with_grant_revoked_When_confirming_own_document_Then_201_and_results_by_author()
    {
        // Given: D69, quem enviou ainda confirma o que enviou depois de perder a concessão.
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        var data = new TestData(api.Database);
        var grant = await data.GrantAsync(child.Id, professional.Id, "tudo");
        var doc = await api.SendDocumentAsync(child, professional, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        await data.RevokeAsync(grant);

        // When
        var response = await professional.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        // Then
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        Assert.Equal(professional.Id.Value, Assert.Single(await ResultsAsync(doc)).Author);
    }

    [Fact]
    public async Task Given_confirmation_in_flight_When_deciding_reading_of_same_page_Then_waits_and_409()
    {
        // Given: uma confirmação em curso segura a linha da página (como o UPDATE do ConfirmarPagina).
        var (doc, items) = await ReadyAsync([Q.Aceitar(1, "hemoglobina", 13.2m), Q.Confirmar(2, "TGO", "fora_da_faixa_plausivel", "tgo", 31m)]);
        await using var confirming = new NpgsqlConnection(api.Database.AdminConnection);
        await confirming.OpenAsync();
        await using var tx = await confirming.BeginTransactionAsync();
        await using (var lockPage = new NpgsqlCommand(
            "update documents.pages set confirmed_by = @u, confirmed_at = now() where document_id = @d and number = 1", confirming, tx))
        {
            lockPage.Parameters.AddWithValue("u", doc.Child.Guardian.Id.Value);
            lockPage.Parameters.AddWithValue("d", doc.Id);
            await lockPage.ExecuteNonQueryAsync();
        }

        // When: a decisão chega antes do commit da confirmação.
        var decision = DecideAsync(doc.Child.Guardian.Client, items[1], "nao_e_exame");
        await Task.Delay(500);
        var finishedBeforeCommit = decision.IsCompleted;
        await tx.CommitAsync();
        var response = await decision;

        // Then: esperou a confirmação e viu a página já confirmada.
        Assert.False(finishedBeforeCommit);
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
    }

    [Fact]
    public async Task Given_collected_date_to_confirm_When_confirming_without_date_Then_400_and_with_date_Then_201()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)) is var q
            ? q with { Documento = q.Documento! with { DataColeta = new(null, "confirmar", ["sem_data_de_coleta"]) } }
            : q);
        await api.PollAsync();

        // When
        var without = await ConfirmAsync(doc);
        var with = await ConfirmAsync(doc, dataColeta: "2026-03-10");

        // Then
        Assert.Equal((HttpStatusCode.BadRequest, HttpStatusCode.Created), (without.StatusCode, with.StatusCode));
        Assert.Equal(new DateTime(2026, 3, 10), Assert.Single(await ResultsAsync(doc)).Collected);
    }

    [Fact]
    public async Task Given_last_page_confirmed_When_done_Then_document_conferido()
    {
        var (doc, _) = await ReadyAsync([Q.Aceitar(1, "hemoglobina", 13.2m)], [Q.Aceitar(1, "glicose_jejum", 88m, "mg/dL")]);

        await ConfirmAsync(doc, page: 1);
        var mid = (await api.DocumentRowAsync(doc.Id)).Status;
        await ConfirmAsync(doc, page: 2);

        Assert.Equal(("aguardando_conferencia", "conferido"), (mid, (await api.DocumentRowAsync(doc.Id)).Status));
    }

    [Fact]
    public async Task Given_document_with_one_failed_page_When_other_pages_confirmed_Then_document_conferido()
    {
        var (doc, _) = await ReadyAsync(null, [Q.Aceitar(1, "hemoglobina", 13.2m)]);

        await ConfirmAsync(doc, page: 2);

        Assert.Equal("conferido", (await api.DocumentRowAsync(doc.Id)).Status);
    }

    [Fact]
    public async Task Given_api_cache_with_older_catalog_When_confirming_corrected_item_Then_saved_in_unit_of_document_catalog()
    {
        // Given: a API guarda o catálogo 0.1.0 em memória; o motor passa a publicar o 0.2.0, que traz a ferritina, e lê
        // o laudo com ele. A tela abriu as leituras em outra instância da API (por isso o id sai do banco, por fora).
        api.Clock.Advance(TimeSpan.FromHours(1));
        var versions = new Dictionary<string, string>(Q.VersoesLeitura) { ["catalogo"] = "0.2.0" };
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.SemConversao(1, "ferritina", 80m, "ug/L")) with { Versoes = versions });
        await doc.Child.Guardian.Client.GetAsync($"/api/v1/children/{doc.Child.Id}/exams");
        api.Ingestion.Catalog = FakeIngestion.DefaultCatalog with
        {
            Versao = "0.2.0",
            Exames = [.. FakeIngestion.DefaultCatalog.Exames, new("ferritina", "Ferritina", "bioquimica", "ng/mL", 0)],
        };
        try
        {
            await api.PollAsync();
            var reading = await ReadingIdAsync(doc.Id);
            // A decisão também usa o catálogo da versão do documento (0.2.0, com a ferritina): a unidade exigida
            // aqui é a mesma que a rota de leituras acabou de mostrar, não a do catálogo em memória antes do poll.
            await doc.Child.Guardian.Client.PostAsJsonAsync(
                $"/api/v1/readings/{reading}/decision", new { decisao = "corrigido", valorCorrigido = 80m, unidadeCorrigida = "ng/mL" });

            // When
            var response = await ConfirmAsync(doc);

            // Then: gravado na unidade do catálogo do documento, a mesma que a rota de leituras mostra.
            Assert.Equal(HttpStatusCode.Created, response.StatusCode);
            var readings = await doc.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}/readings");
            var shown = readings.GetProperty("paginas")[0].GetProperty("itens")[0].GetProperty("unidadePadrao").GetString();
            Assert.Equal(("ng/mL", "ng/mL"), (Assert.Single(await ResultsAsync(doc)).Unit, shown));
        }
        finally
        {
            api.Ingestion.Catalog = FakeIngestion.DefaultCatalog;
        }
    }

    [Fact]
    public async Task Given_user_who_did_not_send_When_confirming_Then_404()
    {
        var (doc, _) = await ReadyAsync([Q.Aceitar(1, "hemoglobina", 13.2m)]);
        var pro = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(doc.Child.Id, pro.Id, "tudo");

        var response = await pro.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });

        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.Empty(await ResultsAsync(doc));
    }

    [Theory]
    [InlineData("update exams.results set value = 0")]
    [InlineData("delete from exams.results")]
    [InlineData("update exams.readings set value = 0")]
    public async Task Given_app_role_When_update_or_delete_results_or_readings_Then_permission_denied(string sql)
    {
        await using var conn = new NpgsqlConnection(api.Database.AppConnection);
        await conn.OpenAsync();

        var error = await Assert.ThrowsAsync<PostgresException>(() => new NpgsqlCommand(sql, conn).ExecuteNonQueryAsync());

        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, error.SqlState);
    }

    [Fact]
    public async Task Given_author_When_inserting_result_pointing_to_another_child_directly_in_db_Then_rls_rejects()
    {
        // Given: o autor do documento, direto no banco como sanduleak_app (a segunda barreira, sem a API).
        var (doc, _) = await ReadyAsync([Q.Aceitar(1, "hemoglobina", 13.2m)]);
        var other = await ChildFactory.WithGuardian(api, doc.Child.Guardian);
        await using var conn = new NpgsqlConnection(api.Database.AppConnection);
        await conn.OpenAsync();
        await using var tx = await conn.BeginTransactionAsync();
        await using (var who = new NpgsqlCommand("select set_config('app.user_id', @u, true)", conn, tx))
        {
            who.Parameters.AddWithValue("u", doc.Child.Guardian.Id.Value.ToString());
            await who.ExecuteNonQueryAsync();
        }

        // When: resultado do documento da criança A gravado na curva da criança B.
        await using var insert = new NpgsqlCommand("""
            insert into exams.results (id, child_id, exam_code, value, collected_at, document_id, reading_id, confirmed_by, confirmed_at)
            select gen_random_uuid(), @other, 'hemoglobina', 1, current_date, r.document_id, r.id, @u, now()
            from exams.readings r where r.document_id = @d limit 1
            """, conn, tx);
        insert.Parameters.AddWithValue("other", other.Id.Value);
        insert.Parameters.AddWithValue("u", doc.Child.Guardian.Id.Value);
        insert.Parameters.AddWithValue("d", doc.Id);
        var error = await Assert.ThrowsAsync<PostgresException>(() => insert.ExecuteNonQueryAsync());

        // Then
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, error.SqlState);
    }

    private async Task<Guid> ReadingIdAsync(Guid document)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select id from exams.readings where document_id = @d", conn);
        cmd.Parameters.AddWithValue("d", document);
        return (Guid)(await cmd.ExecuteScalarAsync())!;
    }

    private sealed record ResultRow(string Code, decimal Value, string? Unit, string? Ref, string? Lab, DateTime Collected, Guid Author, string Versions);

    private async Task<List<ResultRow>> ResultsAsync(SentDocument doc)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("""
            select exam_code, value, unit, ref_text, lab_name, collected_at, confirmed_by, versions::text
            from exams.results where document_id = @d order by confirmed_at
            """, conn);
        cmd.Parameters.AddWithValue("d", doc.Id);
        var rows = new List<ResultRow>();
        await using var r = await cmd.ExecuteReaderAsync();
        while (await r.ReadAsync())
        {
            rows.Add(new ResultRow(r.GetString(0), r.GetDecimal(1), r.IsDBNull(2) ? null : r.GetString(2), r.IsDBNull(3) ? null : r.GetString(3),
                r.IsDBNull(4) ? null : r.GetString(4), r.GetDateTime(5), r.GetGuid(6), r.GetString(7)));
        }

        return rows;
    }
}
