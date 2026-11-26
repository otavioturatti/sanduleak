using Npgsql;
using Sanduleak.Core.Shared;

namespace Sanduleak.TestKit;

public sealed record DocumentRow(string Protocol, string Status, string Source, string AsText);

/// <summary>Leituras do banco por fora das políticas (superusuário ou leitor do registro), só para conferir efeitos.</summary>
public static class DbProbes
{
    public static async Task<DocumentRow> DocumentRowAsync(this SanduleakApiFactory api, Guid documentId)
    {
        ArgumentNullException.ThrowIfNull(api);
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(
            "select ingestion_protocol, status, source, d::text from documents.documents d where id = @id", conn);
        cmd.Parameters.AddWithValue("id", documentId);
        await using var reader = await cmd.ExecuteReaderAsync();
        if (!await reader.ReadAsync())
        {
            throw new InvalidOperationException("documento não encontrado");
        }

        return new DocumentRow(reader.GetString(0), reader.GetString(1), reader.GetString(2), reader.GetString(3));
    }

    public static async Task<long> CountDocumentsAsync(this SanduleakApiFactory api, ChildId child)
    {
        ArgumentNullException.ThrowIfNull(api);
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select count(*) from documents.documents where child_id = @c", conn);
        cmd.Parameters.AddWithValue("c", child.Value);
        return (long)(await cmd.ExecuteScalarAsync())!;
    }

    /// <summary>Os eventos da cadeia da criança, como "acao:resultado", em ordem.</summary>
    public static async Task<List<string>> AuditAsync(this SanduleakApiFactory api, ChildId child)
    {
        ArgumentNullException.ThrowIfNull(api);
        await using var conn = new NpgsqlConnection(api.Database.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select action || ':' || result from audit.events where child = @c order by seq", conn);
        cmd.Parameters.AddWithValue("c", child.Value);
        var list = new List<string>();
        await using var reader = await cmd.ExecuteReaderAsync();
        while (await reader.ReadAsync())
        {
            list.Add(reader.GetString(0));
        }

        return list;
    }

    /// <summary>Eventos (ação:resultado) de um alvo, em qualquer cadeia; a de operação grava sem criança.</summary>
    public static async Task<List<string>> AuditForTargetAsync(this SanduleakApiFactory api, Guid target)
    {
        ArgumentNullException.ThrowIfNull(api);
        await using var conn = new NpgsqlConnection(api.Database.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select action || ':' || result from audit.events where target = @t order by at, seq", conn);
        cmd.Parameters.AddWithValue("t", target.ToString());
        var list = new List<string>();
        await using var reader = await cmd.ExecuteReaderAsync();
        while (await reader.ReadAsync())
        {
            list.Add(reader.GetString(0));
        }

        return list;
    }
}

public sealed record SentDocument(Guid Id, string Protocol, TestChild Child);

public static class DocumentSteps
{
    /// <summary>Cria criança com responsável aprovado, roteiriza o motor e envia um PDF fictício pela rota.</summary>
    public static async Task<SentDocument> SendDocumentAsync(
        this SanduleakApiFactory api, params Func<string, Sanduleak.Core.Modules.Ingestion.Contracts.IngestionQuery>[] script)
    {
        ArgumentNullException.ThrowIfNull(api);
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        return await api.SendDocumentAsync(child, child.Guardian, script);
    }

    public static async Task<SentDocument> SendDocumentAsync(
        this SanduleakApiFactory api, TestChild child, TestUser sender,
        params Func<string, Sanduleak.Core.Modules.Ingestion.Contracts.IngestionQuery>[] script)
    {
        ArgumentNullException.ThrowIfNull(api);
        ArgumentNullException.ThrowIfNull(child);
        ArgumentNullException.ThrowIfNull(sender);
        var protocol = api.Ingestion.Script(script);
        var content = new System.Net.Http.ByteArrayContent(PdfFactory.Fictitious());
        content.Headers.ContentType = new System.Net.Http.Headers.MediaTypeHeaderValue("application/pdf");
        var response = await sender.Client.PostAsync($"/api/v1/children/{child.Id}/documents", content);
        response.EnsureSuccessStatusCode();
        var body = await System.Net.Http.Json.HttpContentJsonExtensions.ReadFromJsonAsync<System.Text.Json.JsonElement>(response.Content);
        return new SentDocument(body.GetProperty("documentId").GetGuid(), protocol, child);
    }
}

public static class PollSteps
{
    /// <summary>Avança o relógio falso e roda o acompanhamento do Worker, como o serviço de fundo faria.</summary>
    public static async Task PollAsync(this SanduleakApiFactory api, int times = 1)
    {
        ArgumentNullException.ThrowIfNull(api);
        for (var i = 0; i < times; i++)
        {
            api.Clock.Advance(TimeSpan.FromSeconds(61));
            await new Sanduleak.Core.Modules.Documents.Acompanhar.IngestionPoller(
                api.Database.CreateWorkerContext, api.Ingestion, api.Clock).PollOnceAsync(1000, CancellationToken.None);
        }
    }
}
