using System.Net.Http.Json;
using Microsoft.EntityFrameworkCore;
using Npgsql;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Data;

/// <summary>
/// Segunda barreira das tabelas novas do Plano 2: SQL escrito à mão como sanduleak_app, sem o filtro das rotas.
/// A política corta a leitura, e o que é só inserção não aceita update nem delete de ninguém.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class TabelasDoPlano2Tests(SanduleakApiFactory api)
{
    private async Task<long> CountAsAsync(UserId user, string sql, Guid child)
    {
        await using var ctx = api.Database.CreateAppContext(user);
        await using var tx = await ctx.Database.BeginTransactionAsync();
        return await ctx.Database.SqlQueryRaw<long>(sql, child).SingleAsync();
    }

    [Fact]
    public async Task Given_professional_essencial_When_selecting_timeline_by_hand_Then_only_own_entries()
    {
        // Given (duas entradas conferidas: uma da família, uma do profissional)
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        var data = new TestData(api.Database);
        await data.GrantAsync(child.Id, professional.Id, "essencial");
        foreach (var author in new[] { child.Guardian.Id, professional.Id })
        {
            await data.ExecAsync("""
                with d as (
                    insert into documents.documents (id, child_id, uploaded_by, source, status, ingestion_protocol, module_state,
                                                     created_at, updated_at)
                    values (gen_random_uuid(), @c, @u, 'familia', 'conferido', gen_random_uuid()::text, 'pronto', now(), now())
                    returning id)
                insert into timeline.entries (id, child_id, kind, document_id, author_id, created_at)
                select gen_random_uuid(), @c, 'exame', d.id, @u, now() from d
                """, ("c", child.Id.Value), ("u", author.Value));
        }

        // When
        var seen = await CountAsAsync(professional.Id,
            "select count(*) as \"Value\" from timeline.entries where child_id = {0}", child.Id.Value);
        var family = await CountAsAsync(child.Guardian.Id,
            "select count(*) as \"Value\" from timeline.entries where child_id = {0}", child.Id.Value);

        // Then
        Assert.Equal((1L, 2L), (seen, family));
    }

    [Fact]
    public async Task Given_two_schools_When_selecting_observations_by_hand_Then_each_sees_only_own()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var data = new TestData(api.Database);
        var schools = new List<TestUser>();
        for (var i = 0; i < 2; i++)
        {
            var school = await UserFactory.OfKind(api, "escola");
            await data.GrantAsync(child.Id, school.Id, "essencial");
            await school.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/observations", new { tema = "rotina", texto = "Texto de teste." });
            schools.Add(school);
        }

        // When
        var seen = await CountAsAsync(schools[1].Id,
            "select count(*) as \"Value\" from school.observations where child_id = {0}", child.Id.Value);

        // Then
        Assert.Equal(1, seen);
    }

    [Fact]
    public async Task Given_professional_not_recipient_When_selecting_alerts_by_hand_Then_zero_rows()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var data = new TestData(api.Database);
        var recipient = await UserFactory.Profissional(api);
        var other = await UserFactory.Profissional(api);
        await data.GrantAsync(child.Id, recipient.Id, "tudo");
        await data.GrantAsync(child.Id, other.Id, "tudo");
        await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/alerts",
            new { texto = "Alerta de teste.", destinatarios = new[] { recipient.Id.Value } });

        // When
        var alerts = await CountAsAsync(other.Id, "select count(*) as \"Value\" from alerts.alerts where child_id = {0}", child.Id.Value);
        var recipients = await CountAsAsync(other.Id, "select count(*) as \"Value\" from alerts.recipients where child_id = {0}", child.Id.Value);

        // Then
        Assert.Equal((0L, 0L), (alerts, recipients));
    }

    [Theory]
    [InlineData("update children.about_versions set content = 'x' where child_id = {0}")]
    [InlineData("delete from children.about_versions where child_id = {0}")]
    [InlineData("update timeline.entries set kind = 'documento' where child_id = {0}")]
    [InlineData("delete from timeline.entries where child_id = {0}")]
    [InlineData("update school.observations set body = 'x' where child_id = {0}")]
    [InlineData("delete from school.observations where child_id = {0}")]
    [InlineData("update alerts.alerts set body = 'x' where child_id = {0}")]
    [InlineData("delete from alerts.alerts where child_id = {0}")]
    [InlineData("delete from alerts.recipients where child_id = {0}")]
    [InlineData("delete from access.first_accesses where child_id = {0}")]
    public async Task Given_insert_only_table_When_guardian_updates_or_deletes_by_hand_Then_refused(string sql)
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        await using var ctx = api.Database.CreateAppContext(child.Guardian.Id);
        await using var tx = await ctx.Database.BeginTransactionAsync();

        // When
        var error = await Assert.ThrowsAsync<PostgresException>(() => ctx.Database.ExecuteSqlRawAsync(sql, child.Id.Value));

        // Then (42501: sem permissão)
        Assert.Equal("42501", error.SqlState);
    }
}
