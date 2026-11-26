using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.Core.Modules.Review;
using Sanduleak.Core.Shared;

namespace Sanduleak.TestKit;

public sealed record TestChild(ChildId Id, TestUser Guardian);

public static class ChildFactory
{
    /// <summary>PNG mínimo, fictício: só a assinatura e o começo do cabeçalho.</summary>
    public static readonly byte[] FakePng = [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0, 0, 0, 13];

    /// <summary>O formulário de criar histórico, com as duas provas fictícias.</summary>
    public static MultipartFormDataContent Form(string nome, string dataNascimento, byte[]? certidao = null, byte[]? documento = null)
    {
        var form = new MultipartFormDataContent
        {
            { new StringContent(nome), "nome" },
            { new StringContent(dataNascimento), "dataNascimento" },
        };
        form.Add(File(certidao ?? FakePng), "certidao", "certidao.png");
        form.Add(File(documento ?? PdfFactory.Fictitious()), "documentoResponsavel", "documento.pdf");
        return form;
    }

    /// <summary>Cria a criança pela rota e aprova o vínculo pelo comando local: o histórico já vale.</summary>
    public static async Task<TestChild> WithGuardian(SanduleakApiFactory api, TestUser guardian)
    {
        ArgumentNullException.ThrowIfNull(api);
        var child = await Pending(api, guardian);
        await BondApproval.ApproveAsync(api.Database.ReviewConnection, child.Id, "conferência local de teste", CancellationToken.None);
        return child;
    }

    /// <summary>Cria a criança pela rota, com o vínculo ainda pendente na fila do time.</summary>
    public static async Task<TestChild> Pending(SanduleakApiFactory api, TestUser guardian)
    {
        ArgumentNullException.ThrowIfNull(api);
        ArgumentNullException.ThrowIfNull(guardian);
        var response = await guardian.Client.PostAsync("/api/v1/children", Form("Criança Fictícia", "2020-03-14"));
        response.EnsureSuccessStatusCode();
        var body = await response.Content.ReadFromJsonAsync<JsonElement>();
        return new TestChild(new ChildId(body.GetProperty("childId").GetGuid()), guardian);
    }

    private static ByteArrayContent File(byte[] bytes)
    {
        var content = new ByteArrayContent(bytes);
        content.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
        return content;
    }
}

public static class PdfFactory
{
    /// <summary>Bytes que começam como PDF, com conteúdo aleatório: nunca um PDF real nem dado de saúde.</summary>
    public static byte[] Fictitious() =>
        [.. "%PDF-1.7 ficticio\n"u8.ToArray(), .. System.Security.Cryptography.RandomNumberGenerator.GetBytes(64)];
}
