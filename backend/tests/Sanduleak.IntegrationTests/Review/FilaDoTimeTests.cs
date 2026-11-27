using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.Extensions.DependencyInjection;
using Npgsql;
using Sanduleak.Core.Modules.Review.Contracts;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Review;

[Collection(ApiCompartilhada.Name)]
public sealed class FilaDoTimeTests(SanduleakApiFactory api)
{
    private Task<TestUser> RevisorAsync() => UserFactory.OfKind(api, "revisor");

    /// <summary>O item pendente da pessoa na fila, achado pela lista do revisor.</summary>
    private static async Task<JsonElement> ItemAsync(TestUser revisor, string tipo, UserId subject)
    {
        string? cursor = null;
        do
        {
            var page = await revisor.Client.GetFromJsonAsync<JsonElement>(
                $"/api/v1/review/queue?tipo={tipo}" + (cursor is null ? "" : $"&cursor={cursor}"));
            foreach (var item in page.GetProperty("items").EnumerateArray())
            {
                if (item.GetProperty("subjectId").GetGuid() == subject.Value)
                {
                    return item;
                }
            }

            cursor = page.TryGetProperty("nextCursor", out var n) && n.ValueKind == JsonValueKind.String ? n.GetString() : null;
        }
        while (cursor is not null);

        throw new InvalidOperationException("item não está na fila");
    }

    private static Task<HttpResponseMessage> DecideAsync(TestUser revisor, JsonElement item, object body) =>
        revisor.Client.PostAsJsonAsync($"/api/v1/review/{item.GetProperty("itemId").GetGuid()}/decision", body);

    private async Task<string[]> EvidenceKeysAsync(Guid item)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select evidence_keys from review.queue where id = @i", conn);
        cmd.Parameters.AddWithValue("i", item);
        return (string[])(await cmd.ExecuteScalarAsync())!;
    }

    /// <summary>Convite aceito por uma conta nova de profissional: nasce o item de selo.</summary>
    private async Task<(TestChild Child, TestUser Professional)> InvitedProfessionalAsync()
    {
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var email = UserFactory.NewEmail();
        var phone = UserFactory.NewPhone();
        await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = email, tipoContato = "email", tipoUsuario = "profissional", nivel = "tudo" });
        var token = api.LastInviteToken(email);
        var client = api.CreateApiClient();
        await client.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new { contato = email });
        var code = api.LastCode(email);
        // Conta nova: o celular digitado recebe o próprio código antes de a conta nascer (achado R1-1).
        await client.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new
        {
            codigo = code,
            nome = "Profissional Fictícia",
            email,
            celular = phone,
            deviceId = "aparelho-convite",
        });
        var accepted = await client.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new
        {
            codigo = code,
            nome = "Profissional Fictícia",
            email,
            celular = phone,
            deviceId = "aparelho-convite",
            codigoDoOutroContato = api.LastCode(phone),
        });
        Assert.Equal(HttpStatusCode.NoContent, accepted.StatusCode);
        return (child, new TestUser(await api.UserIdAsync(email), email, phone, client));
    }

    [Fact]
    public async Task Given_bond_item_When_approved_Then_guardian_can_invite_and_evidence_deleted_from_storage()
    {
        // Given
        var child = await ChildFactory.Pending(api, await UserFactory.Responsavel(api));
        var revisor = await RevisorAsync();
        var item = await ItemAsync(revisor, "vinculo", child.Guardian.Id);
        var keys = await EvidenceKeysAsync(item.GetProperty("itemId").GetGuid());
        Assert.Equal(2, keys.Length);

        // When
        var decision = await DecideAsync(revisor, item, new { decisao = "aprovado", @base = "Certidão e documento conferem." });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, decision.StatusCode);
        var invite = await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = UserFactory.NewEmail(), tipoContato = "email", tipoUsuario = "profissional", nivel = "tudo" });
        Assert.Equal(HttpStatusCode.Created, invite.StatusCode);
        var storage = api.Services.GetRequiredService<IObjectStorage>();
        foreach (var key in keys)
        {
            Assert.False(await storage.ExistsAsync(ReviewBuckets.Vinculo, key, CancellationToken.None));
        }
    }

    [Fact]
    public async Task Given_evidence_left_by_failed_delete_When_next_decision_runs_Then_object_and_pending_row_removed()
    {
        // Given (revisão final, Important 4: prova que o S3 não apagou fica registrada e sai na próxima decisão)
        var storage = api.Services.GetRequiredService<IObjectStorage>();
        using var leftover = new MemoryStream(ChildFactory.FakePng);
        var key = await storage.PutAsync(ReviewBuckets.Vinculo, leftover, "image/png", CancellationToken.None);
        await new TestData(api.Database).ExecAsync(
            "insert into review.evidence_purge (bucket, key, created_at) values (@b, @k, now())", ("b", ReviewBuckets.Vinculo), ("k", key));
        var child = await ChildFactory.Pending(api, await UserFactory.Responsavel(api));
        var revisor = await RevisorAsync();
        var item = await ItemAsync(revisor, "vinculo", child.Guardian.Id);

        // When
        var decision = await DecideAsync(revisor, item, new { decisao = "aprovado", @base = "Confere." });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, decision.StatusCode);
        Assert.False(await storage.ExistsAsync(ReviewBuckets.Vinculo, key, CancellationToken.None));
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select count(*) from review.evidence_purge where key = @k", conn);
        cmd.Parameters.AddWithValue("k", key);
        Assert.Equal(0L, (long)(await cmd.ExecuteScalarAsync())!);
    }

    [Fact]
    public async Task Given_bond_item_When_refused_Then_child_stays_closed_to_guardian()
    {
        // Given
        var child = await ChildFactory.Pending(api, await UserFactory.Responsavel(api));
        var revisor = await RevisorAsync();
        var item = await ItemAsync(revisor, "vinculo", child.Guardian.Id);
        var keys = await EvidenceKeysAsync(item.GetProperty("itemId").GetGuid());

        // When
        var decision = await DecideAsync(revisor, item, new { decisao = "recusado", @base = "Certidão ilegível." });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, decision.StatusCode);
        await Assert.ThrowsAsync<InvalidOperationException>(() => ItemAsync(revisor, "vinculo", child.Guardian.Id));
        var storage = api.Services.GetRequiredService<IObjectStorage>();
        foreach (var key in keys)
        {
            Assert.False(await storage.ExistsAsync(ReviewBuckets.Vinculo, key, CancellationToken.None));
        }

        Assert.Equal(HttpStatusCode.NotFound, (await child.Guardian.Client.GetAsync($"/api/v1/children/{child.Id}/about")).StatusCode);
        var invite = await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = UserFactory.NewEmail(), tipoContato = "email", tipoUsuario = "profissional", nivel = "tudo" });
        Assert.Equal(HttpStatusCode.NotFound, invite.StatusCode);
    }

    [Fact]
    public async Task Given_pending_item_When_getting_evidence_Then_file_and_after_decision_404()
    {
        // Given
        var child = await ChildFactory.Pending(api, await UserFactory.Responsavel(api));
        var revisor = await RevisorAsync();
        var item = await ItemAsync(revisor, "vinculo", child.Guardian.Id);
        var url = $"/api/v1/review/{item.GetProperty("itemId").GetGuid()}/evidence?n=1";

        // When
        var before = await revisor.Client.GetAsync(url);
        await DecideAsync(revisor, item, new { decisao = "aprovado", @base = "Confere." });
        var after = await revisor.Client.GetAsync(url);

        // Then
        Assert.Equal(HttpStatusCode.OK, before.StatusCode);
        Assert.Equal(ChildFactory.FakePng, await before.Content.ReadAsByteArrayAsync());
        Assert.Equal(HttpStatusCode.NotFound, after.StatusCode);
        // a certidão não fica no cache do navegador, sai como anexo e a abertura vai para a cadeia da criança
        Assert.Contains("no-store", before.Headers.CacheControl?.ToString(), StringComparison.Ordinal);
        Assert.Equal("attachment", before.Content.Headers.ContentDisposition?.DispositionType);
        Assert.Contains("vinculo.ver_prova:permitido", await api.AuditAsync(child.Id));
    }

    [Fact]
    public async Task Given_revisor_When_creating_child_or_deciding_own_item_Then_refused()
    {
        // Given (revisão final: o revisor não vira responsável por conta própria)
        var revisor = await RevisorAsync();
        var child = await ChildFactory.Pending(api, await UserFactory.Responsavel(api));
        await new TestData(api.Database).ExecAsync("""
            insert into review.queue (id, kind, child_id, subject_id, evidence_keys, status, created_at)
            values (gen_random_uuid(), 'vinculo', @c, @r, '{}', 'pendente', now())
            """, ("c", child.Id.Value), ("r", revisor.Id.Value));
        var own = await ItemAsync(revisor, "vinculo", revisor.Id);

        // When
        var created = await revisor.Client.PostAsync("/api/v1/children", ChildFactory.Form("Criança Fictícia", "2020-03-14"));
        var decided = await DecideAsync(revisor, own, new { decisao = "aprovado", @base = "Eu mesmo." });

        // Then
        Assert.Equal(HttpStatusCode.NotFound, created.StatusCode);
        Assert.Equal(HttpStatusCode.Conflict, decided.StatusCode);
    }

    [Fact]
    public async Task Given_non_revisor_When_calling_review_Then_404()
    {
        // Given
        var child = await ChildFactory.Pending(api, await UserFactory.Responsavel(api));
        var item = await ItemAsync(await RevisorAsync(), "vinculo", child.Guardian.Id);
        var id = item.GetProperty("itemId").GetGuid();
        var professional = await UserFactory.Profissional(api);

        // When
        var calls = new[]
        {
            await professional.Client.GetAsync("/api/v1/review/queue?tipo=vinculo"),
            await professional.Client.GetAsync($"/api/v1/review/{id}/evidence?n=1"),
            await child.Guardian.Client.PostAsJsonAsync($"/api/v1/review/{id}/decision", new { decisao = "aprovado", @base = "Eu mesmo." }),
        };

        // Then
        Assert.All(calls, r => Assert.Equal(HttpStatusCode.NotFound, r.StatusCode));
        Assert.Equal(HttpStatusCode.NotFound, (await child.Guardian.Client.GetAsync($"/api/v1/children/{child.Id}/about")).StatusCode);
    }

    [Fact]
    public async Task Given_seal_approved_When_listing_professional_records_Then_verificado_true()
    {
        // Given
        var (child, professional) = await InvitedProfessionalAsync();
        await professional.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/alerts", new { texto = "Retorno em 30 dias.", destinatarios = "todos" });
        var before = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/alerts");
        var revisor = await RevisorAsync();
        var item = await ItemAsync(revisor, "selo", professional.Id);

        // When
        var decision = await DecideAsync(revisor, item,
            new { decisao = "aprovado", @base = "Registro ativo no conselho.", conselho = "CRM", numero = "123456", uf = "MG" });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, decision.StatusCode);
        Assert.Equal("Profissional Fictícia", item.GetProperty("nome").GetString());
        Assert.False(before.GetProperty("items")[0].GetProperty("verificado").GetBoolean());
        var after = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/alerts");
        Assert.True(after.GetProperty("items")[0].GetProperty("verificado").GetBoolean());
    }

    [Theory]
    [InlineData(null, "UF faltando", "CRM", "123456", null)]
    [InlineData("talvez", "Decisão fora da lista", "CRM", "123456", "MG")]
    [InlineData("aprovado", "", "CRM", "123456", "MG")]
    public async Task Given_invalid_decision_When_deciding_seal_Then_400_and_still_pending(
        string? decisao, string basis, string? conselho, string? numero, string? uf)
    {
        // Given
        var (_, professional) = await InvitedProfessionalAsync();
        var revisor = await RevisorAsync();
        var item = await ItemAsync(revisor, "selo", professional.Id);

        // When
        var response = await DecideAsync(revisor, item, new { decisao = decisao ?? "aprovado", @base = basis, conselho, numero, uf });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Equal(item.GetProperty("itemId").GetGuid(), (await ItemAsync(revisor, "selo", professional.Id)).GetProperty("itemId").GetGuid());
    }

    [Fact]
    public async Task Given_decision_When_done_Then_event_has_actor_time_and_basis()
    {
        // Given
        var child = await ChildFactory.Pending(api, await UserFactory.Responsavel(api));
        var revisor = await RevisorAsync();
        var item = await ItemAsync(revisor, "vinculo", child.Guardian.Id);

        // When
        await DecideAsync(revisor, item, new { decisao = "aprovado", @base = "Certidão confere com o documento." });
        var again = await DecideAsync(revisor, item, new { decisao = "recusado", @base = "Mudei de ideia." });

        // Then
        Assert.Equal(HttpStatusCode.Conflict, again.StatusCode);
        await using var audit = new NpgsqlConnection(api.Database.AuditReaderConnection);
        await audit.OpenAsync();
        await using (var cmd = new NpgsqlCommand(
            "select actor, at from audit.events where child = @c and action = 'vinculo.aprovar' and result = 'permitido'", audit))
        {
            cmd.Parameters.AddWithValue("c", child.Id.Value);
            await using var r = await cmd.ExecuteReaderAsync();
            Assert.True(await r.ReadAsync());
            Assert.Equal(revisor.Id.Value, r.GetGuid(0));
        }

        await using var admin = new NpgsqlConnection(api.Database.AdminConnection);
        await admin.OpenAsync();
        await using var row = new NpgsqlCommand("select decided_by, decided_at is not null, basis, status from review.queue where id = @i", admin);
        row.Parameters.AddWithValue("i", item.GetProperty("itemId").GetGuid());
        await using var q = await row.ExecuteReaderAsync();
        await q.ReadAsync();
        Assert.Equal((revisor.Id.Value, true, "Certidão confere com o documento.", "aprovado"),
            (q.GetGuid(0), q.GetBoolean(1), q.GetString(2), q.GetString(3)));
    }
}
