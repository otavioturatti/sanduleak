using System.Net;
using System.Net.Http.Json;
using Npgsql;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Data;

/// <summary>
/// Segunda barreira da conferência (validação do back, R3-5), a mesma regra de exams.results: confirmar página, levar o
/// documento a conferido e criar a entrada da linha do tempo (exame ou documento) só quem enviou ou quem validou o
/// documento, e a entrada sai com quem enviou como autor. O caminho do validador está em ManualEValidacaoTests.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class PoliticasDeConferenciaTests(SanduleakApiFactory api)
{
    private const string InsertEntry = """
        insert into timeline.entries (id, child_id, kind, document_id, author_id, created_at)
        values (gen_random_uuid(), @c, 'exame', @d, @author, now())
        """;

    private async Task<(TestChild Child, TestUser Professional, Guid Document)> ProfessionalDocumentAsync()
    {
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(child.Id, professional.Id, "tudo");
        var doc = await api.SendDocumentAsync(child, professional, p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
        await api.PollAsync();
        return (child, professional, doc.Id);
    }

    private sealed record State(string Status, Guid? ConfirmedBy, Guid? EntryAuthor);

    private async Task<State> StateAsync(Guid document)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("""
            select d.status,
                   (select p.confirmed_by from documents.pages p where p.document_id = d.id and p.number = 1),
                   (select e.author_id from timeline.entries e where e.document_id = d.id)
            from documents.documents d where d.id = @d
            """, conn);
        cmd.Parameters.AddWithValue("d", document);
        await using var r = await cmd.ExecuteReaderAsync();
        await r.ReadAsync();
        return new State(r.GetString(0), r.IsDBNull(1) ? null : r.GetGuid(1), r.IsDBNull(2) ? null : r.GetGuid(2));
    }

    [Fact]
    public async Task Given_document_sent_by_professional_When_guardian_confirms_page_and_status_by_hand_Then_nothing_changes()
    {
        // Given: documento lido e aguardando conferência, enviado por um profissional.
        var (child, professional, document) = await ProfessionalDocumentAsync();

        // When: o responsável, como sanduleak_app, tenta confirmar a página (continua invisível para ele: 0 linhas).
        int pageRows;
        await using (var app = await ComoApp.BeginAsync(api.Database, child.Guardian.Id))
        {
            pageRows = await app.ExecAsync(
                "update documents.pages set confirmed_by = @g, confirmed_at = now() where document_id = @d and number = 1",
                ("g", child.Guardian.Id.Value), ("d", document));
            await app.CommitAsync();
        }

        // E tenta levar o documento a conferido: a política do descarte (DescarteDaFamilia) dá à família a visão da
        // linha para a transição a "descartado"; tentar qualquer outro status passa pela USING e falha no WITH CHECK.
        PostgresException statusError;
        await using (var app = await ComoApp.BeginAsync(api.Database, child.Guardian.Id))
        {
            statusError = await Assert.ThrowsAsync<PostgresException>(() => app.ExecAsync(
                "update documents.documents set status = 'conferido', updated_at = now() where id = @d", ("d", document)));
        }

        var after = await StateAsync(document);
        var confirm = await professional.Client.PostAsJsonAsync($"/api/v1/documents/{document}/pages/1/confirm", new { dataColeta = (string?)null });

        // Then: o banco não deixa o responsável mexer; quem enviou confirma depois, e a entrada sai com ele de autor.
        Assert.Equal(0, pageRows);
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, statusError.SqlState);
        Assert.Equal(new State("aguardando_conferencia", null, null), after);
        Assert.Equal(HttpStatusCode.Created, confirm.StatusCode);
        Assert.Equal(new State("conferido", professional.Id.Value, professional.Id.Value), await StateAsync(document));
    }

    [Fact]
    public async Task Given_conferido_document_without_entry_When_guardian_inserts_entry_with_uploader_as_author_by_hand_Then_refused()
    {
        // Given: documento do profissional já conferido, ainda sem entrada na linha do tempo.
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        var data = new TestData(api.Database);
        await data.GrantAsync(child.Id, professional.Id, "tudo");
        var document = Guid.CreateVersion7();
        await data.ExecAsync("""
            insert into documents.documents (id, child_id, uploaded_by, source, status, ingestion_protocol, module_state,
                                             created_at, updated_at)
            values (@id, @c, @u, 'profissional', 'conferido', gen_random_uuid()::text, 'pronto', now(), now())
            """, ("id", document), ("c", child.Id.Value), ("u", professional.Id.Value));

        // When
        PostgresException byGuardian;
        await using (var app = await ComoApp.BeginAsync(api.Database, child.Guardian.Id))
        {
            byGuardian = await Assert.ThrowsAsync<PostgresException>(() =>
                app.ExecAsync(InsertEntry, ("c", child.Id.Value), ("d", document), ("author", professional.Id.Value)));
        }

        int byUploader;
        await using (var app = await ComoApp.BeginAsync(api.Database, professional.Id))
        {
            byUploader = await app.ExecAsync(InsertEntry, ("c", child.Id.Value), ("d", document), ("author", professional.Id.Value));
        }

        // Then
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, byGuardian.SqlState);
        Assert.Equal(1, byUploader);
    }

    [Fact]
    public async Task Given_uploader_When_confirming_page_by_hand_in_the_name_of_someone_else_Then_refused()
    {
        // Given
        var (child, professional, document) = await ProfessionalDocumentAsync();

        // When
        await using var app = await ComoApp.BeginAsync(api.Database, professional.Id);
        var error = await Assert.ThrowsAsync<PostgresException>(() => app.ExecAsync(
            "update documents.pages set confirmed_by = @g, confirmed_at = now() where document_id = @d and number = 1",
            ("g", child.Guardian.Id.Value), ("d", document)));

        // Then (confirmed_by é sempre quem confirma)
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, error.SqlState);
    }
}
