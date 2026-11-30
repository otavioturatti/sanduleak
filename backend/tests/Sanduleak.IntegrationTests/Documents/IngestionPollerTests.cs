using System.Net.Http.Json;
using Npgsql;
using Sanduleak.Core.Modules.Documents.Acompanhar;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Documents;

[Collection(ApiCompartilhada.Name)]
public sealed class IngestionPollerTests(SanduleakApiFactory api)
{
    private IngestionPoller Poller() => new(api.Database.CreateWorkerContext, api.Ingestion, api.Clock);

    private async Task PollAsync(int times = 1)
    {
        for (var i = 0; i < times; i++)
        {
            api.Clock.Advance(TimeSpan.FromSeconds(61));
            await Poller().PollOnceAsync(1000, CancellationToken.None);
        }
    }

    [Fact]
    public async Task Given_module_sequence_recebido_abrindo_lendo_pronto_When_polling_until_done_Then_aguardando_conferencia_with_readings()
    {
        // Given
        var doc = await api.SendDocumentAsync(Q.Recebido, Q.Abrindo, p => Q.AguardandoLeitura(p) with { Estado = "lendo" },
            p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m), Q.Confirmar(2, "TGO", "nome_nao_reconhecido")));

        // When
        await PollAsync(times: 4);

        // Then
        var state = await StateAsync(doc);
        Assert.Equal(("aguardando_conferencia", "pronto", 2), (state.Status, state.ModuleState, state.Readings));
        Assert.Null(state.NextPoll);
    }

    [Fact]
    public async Task Given_pronto_all_pages_falhou_When_polling_Then_sem_leitura_automatica_and_no_readings()
    {
        var doc = await api.SendDocumentAsync(p => Q.ProntoPages(p, null, null));

        await PollAsync();

        var state = await StateAsync(doc);
        Assert.Equal(("sem_leitura_automatica", 0), (state.Status, state.Readings));
    }

    [Fact]
    public async Task Given_recusado_When_polling_Then_recusado_with_reason_and_polling_stops()
    {
        var doc = await api.SendDocumentAsync(p => Q.Recusado(p, "senha_de_abertura"));

        await PollAsync();

        var state = await StateAsync(doc);
        Assert.Equal(("recusado", "senha_de_abertura"), (state.Status, state.Recusa));
        Assert.Null(state.NextPoll);
    }

    [Theory]
    [InlineData("aguardando_leitura")]
    [InlineData("lendo")]
    public async Task Given_module_refuses_after_opening_When_polling_Then_recusado_with_event_and_in_timeline_for_sender_only(string opened)
    {
        // Given (achado R4-2: tempo_esgotado, memoria_esgotada e pagina_grande_demais chegam depois de aberto, 8.4)
        var doc = await api.SendDocumentAsync(p => Q.AguardandoLeitura(p) with { Estado = opened }, p => Q.Recusado(p, "tempo_esgotado"));
        await PollAsync();

        // When
        await PollAsync();

        // Then
        var state = await StateAsync(doc);
        Assert.Equal(("recusado", "recusado", "tempo_esgotado"), (state.Status, state.ModuleState, state.Recusa));
        Assert.Null(state.NextPoll);
        Assert.Contains("documento.recusado:permitido", await api.AuditForTargetAsync(doc.Id));
        var document = await doc.Child.Guardian.Client.GetFromJsonAsync<System.Text.Json.JsonElement>($"/api/v1/documents/{doc.Id}");
        Assert.Equal(("recusado", "tempo_esgotado"), (document.GetProperty("status").GetString(), document.GetProperty("recusa").GetString()));
        // O recusado aparece na linha do tempo, mas só para quem enviou, com o motivo (pedido de 28/11/2026).
        var timeline = await doc.Child.Guardian.Client.GetFromJsonAsync<System.Text.Json.JsonElement>($"/api/v1/children/{doc.Child.Id}/timeline");
        var item = Assert.Single(timeline.GetProperty("items").EnumerateArray());
        Assert.Equal(("documento", "recusado", "tempo_esgotado"),
            (item.GetProperty("tipo").GetString(), item.GetProperty("status").GetString(), item.GetProperty("recusa").GetString()));
    }

    [Fact]
    public async Task Given_module_404_for_known_protocol_When_polling_Then_indisponivel_no_motor()
    {
        var doc = await api.SendDocumentAsync(Q.Recebido);
        api.Ingestion.Forget(doc.Protocol);

        await PollAsync();

        Assert.Equal("indisponivel_no_motor", (await StateAsync(doc)).Status);
    }

    [Theory]
    [InlineData("rede")]
    [InlineData("json")]
    public async Task Given_one_document_whose_query_throws_When_polling_batch_Then_other_document_advances_and_broken_is_rescheduled(string kind)
    {
        // Given
        var broken = await api.SendDocumentAsync(Q.Recebido);
        var healthy = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        api.Ingestion.Break(broken.Protocol, kind == "rede" ? new HttpRequestException("fora do ar") : new System.Text.Json.JsonException("fora de forma"));

        // When
        await PollAsync();

        // Then
        Assert.Equal("aguardando_conferencia", (await StateAsync(healthy)).Status);
        var state = await StateAsync(broken);
        Assert.Equal("recebido", state.Status);
        Assert.NotNull(state.NextPoll);
        Assert.Contains("motor.resposta_invalida:falhou", await api.AuditForTargetAsync(broken.Id));
    }

    [Fact]
    public async Task Given_last_ready_page_confirmed_while_lendo_When_module_reaches_pronto_Then_document_conferido()
    {
        // Given
        var doc = await api.SendDocumentAsync(
            p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)) with { Estado = "lendo" },
            p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await PollAsync();
        var confirm = await doc.Child.Guardian.Client.PostAsJsonAsync($"/api/v1/documents/{doc.Id}/pages/1/confirm", new { dataColeta = (string?)null });
        Assert.Equal(System.Net.HttpStatusCode.Created, confirm.StatusCode);

        // When
        await PollAsync();

        // Then (revisão final, Important 3: o caminho do Worker até conferido também gera a entrada da linha do tempo)
        Assert.Equal("conferido", (await StateAsync(doc)).Status);
        var timeline = await doc.Child.Guardian.Client.GetFromJsonAsync<System.Text.Json.JsonElement>($"/api/v1/children/{doc.Child.Id}/timeline");
        var entry = Assert.Single(timeline.GetProperty("items").EnumerateArray());
        Assert.Equal(("exame", "conferido", doc.Id), (entry.GetProperty("tipo").GetString(), entry.GetProperty("status").GetString(),
            entry.GetProperty("documentId").GetGuid()));
    }

    [Fact]
    public async Task Given_invalid_response_When_polling_Then_status_unchanged_and_nothing_written()
    {
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m) with { ValorPadrao = null }));

        await PollAsync();

        var state = await StateAsync(doc);
        Assert.Equal(("recebido", "recebido", 0), (state.Status, state.ModuleState, state.Readings));
        Assert.Contains("motor.resposta_invalida:falhou", await api.AuditForTargetAsync(doc.Id));
    }

    [Fact]
    public async Task Given_no_change_When_polling_repeatedly_Then_interval_doubles_from_2_and_caps_at_60()
    {
        var doc = await api.SendDocumentAsync(Q.Recebido);

        await PollAsync(times: 2);
        var afterTwo = (await StateAsync(doc)).Interval;
        await PollAsync(times: 4);
        var afterSix = (await StateAsync(doc)).Interval;

        Assert.Equal((8, 60), (afterTwo, afterSix));
    }

    [Fact]
    public async Task Given_two_pollers_in_parallel_When_polling_same_documents_Then_each_reading_stored_once()
    {
        // Given
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m), Q.Aceitar(2, "glicose_jejum", 88m, "mg/dL")));
        api.Clock.Advance(TimeSpan.FromSeconds(61));

        // When
        await Task.WhenAll(Poller().PollOnceAsync(1000, CancellationToken.None), Poller().PollOnceAsync(1000, CancellationToken.None));

        // Then
        Assert.Equal(2, (await StateAsync(doc)).Readings);
    }

    [Fact]
    public async Task Given_page_text_with_sql_and_html_When_stored_Then_kept_byte_equal_as_text()
    {
        // Given
        const string hostile = "<script>alert(1)</script>'; drop table exams.readings; --";
        var item = Q.Confirmar(1, hostile, "nome_nao_reconhecido");
        var doc = await api.SendDocumentAsync(p => Q.Pronto(p, item));

        // When
        await PollAsync();

        // Then
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select printed->>'exame' from exams.readings where document_id = @d", conn);
        cmd.Parameters.AddWithValue("d", doc.Id);
        Assert.Equal(hostile, (string?)await cmd.ExecuteScalarAsync());
    }

    private sealed record State(string Status, string ModuleState, string? Recusa, DateTime? NextPoll, int Interval, int Readings);

    private async Task<State> StateAsync(SentDocument doc)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("""
            select status, module_state, recusa, next_poll_at, poll_interval_s,
                   (select count(*)::int from exams.readings r where r.document_id = d.id)
            from documents.documents d where id = @d
            """, conn);
        cmd.Parameters.AddWithValue("d", doc.Id);
        await using var r = await cmd.ExecuteReaderAsync();
        await r.ReadAsync();
        return new State(r.GetString(0), r.GetString(1), r.IsDBNull(2) ? null : r.GetString(2),
            r.IsDBNull(3) ? null : r.GetDateTime(3), r.GetInt32(4), r.GetInt32(5));
    }
}
