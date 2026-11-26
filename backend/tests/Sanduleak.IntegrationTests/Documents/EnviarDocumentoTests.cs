using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.Extensions.DependencyInjection;
using Npgsql;
using Sanduleak.Core.Modules.Ingestion.Contracts;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Documents;

[Collection(ApiCompartilhada.Name)]
public sealed class EnviarDocumentoTests(SanduleakApiFactory api)
{
    private static ByteArrayContent Pdf(byte[]? bytes = null)
    {
        var content = new ByteArrayContent(bytes ?? PdfFactory.Fictitious());
        content.Headers.ContentType = new MediaTypeHeaderValue("application/pdf");
        return content;
    }

    [Fact]
    public async Task Given_guardian_When_sending_pdf_Then_202_document_recebido_with_protocol_and_audit_event()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var protocol = api.Ingestion.Script(IngestionQueryFactory.Recebido);

        // When
        var response = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/documents", Pdf());

        // Then
        Assert.Equal(HttpStatusCode.Accepted, response.StatusCode);
        var body = await response.Content.ReadFromJsonAsync<JsonElement>();
        Assert.Equal("recebido", body.GetProperty("status").GetString());
        var row = await api.DocumentRowAsync(body.GetProperty("documentId").GetGuid());
        Assert.Equal((protocol, "recebido", "familia"), (row.Protocol, row.Status, row.Source));
        Assert.Contains("crianca.enviar_documento:permitido", await api.AuditAsync(child.Id));
    }

    [Fact]
    public async Task Given_motor_receiving_file_When_sending_Then_no_database_transaction_held_meanwhile()
    {
        // Given (ruling adiado do Plano 1: envio lento ao motor não segura conexão do pool numa transação aberta)
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        long? openDuringSend = null;
        api.Ingestion.DuringNextSend(async () =>
        {
            await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
            await conn.OpenAsync();
            await using var cmd = new NpgsqlCommand(
                "select count(*) from pg_stat_activity where usename = 'sanduleak_app' and state like 'idle in transaction%'", conn);
            openDuringSend = (long)(await cmd.ExecuteScalarAsync())!;
        });

        // When
        var response = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/documents", Pdf());

        // Then
        Assert.Equal(HttpStatusCode.Accepted, response.StatusCode);
        Assert.Equal(0, openDuringSend);
        Assert.Contains("crianca.enviar_documento:permitido", await api.AuditAsync(child.Id));
    }

    [Fact]
    public async Task Given_body_over_52428800_bytes_When_sending_Then_413_and_motor_not_called()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var before = api.Ingestion.SendCount;
        var big = new StreamContent(new ZeroStream(52_428_801));
        big.Headers.ContentType = new MediaTypeHeaderValue("application/pdf");
        big.Headers.ContentLength = 52_428_801;

        // When
        var response = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/documents", big);

        // Then
        Assert.Equal(HttpStatusCode.RequestEntityTooLarge, response.StatusCode);
        Assert.Equal(before, api.Ingestion.SendCount);
        Assert.Equal(0, await api.CountDocumentsAsync(child.Id));
    }

    [Fact]
    public async Task Given_motor_busy_When_sending_Then_503_and_no_document_and_no_Permitido_event()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        api.Ingestion.FailNextSendWith(new SendOutcome.Busy());

        // When
        var response = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/documents", Pdf());

        // Then
        Assert.Equal(HttpStatusCode.ServiceUnavailable, response.StatusCode);
        Assert.Equal(0, await api.CountDocumentsAsync(child.Id));
        Assert.DoesNotContain("crianca.enviar_documento:permitido", await api.AuditAsync(child.Id));
    }

    [Fact]
    public async Task Given_motor_offline_When_sending_Then_503_motor_indisponivel_and_no_document()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        api.Ingestion.FailNextSendWith(new SendOutcome.Unavailable());

        // When
        var response = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/documents", Pdf());

        // Then
        Assert.Equal(HttpStatusCode.ServiceUnavailable, response.StatusCode);
        Assert.EndsWith("/motor_indisponivel", (await response.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("type").GetString(), StringComparison.Ordinal);
        Assert.Equal(0, await api.CountDocumentsAsync(child.Id));
    }

    [Fact]
    public void Given_send_route_When_inspecting_body_limit_Then_kestrel_accepts_up_to_52428800_bytes()
    {
        // Given: o TestServer não aplica o limite do Kestrel (padrão 30 MB), então o contrato é o metadado da rota.
        var endpoints = api.Services.GetRequiredService<Microsoft.AspNetCore.Routing.EndpointDataSource>().Endpoints;

        // When
        var send = endpoints.OfType<Microsoft.AspNetCore.Routing.RouteEndpoint>()
            .Single(e => e.RoutePattern.RawText!.EndsWith("/children/{childId:guid}/documents", StringComparison.Ordinal)
                && e.Metadata.GetMetadata<Microsoft.AspNetCore.Routing.IHttpMethodMetadata>()!.HttpMethods.Contains("POST"));

        // Then
        Assert.Equal(52_428_800, send.Metadata.GetMetadata<Microsoft.AspNetCore.Http.Metadata.IRequestSizeLimitMetadata>()?.MaxRequestBodySize);
    }

    [Fact]
    public async Task Given_school_user_When_sending_Then_404_and_motor_not_called()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var school = await UserFactory.OfKind(api, "escola");
        await new TestData(api.Database).GrantAsync(child.Id, school.Id, "tudo");
        var before = api.Ingestion.SendCount;

        // When
        var response = await school.Client.PostAsync($"/api/v1/children/{child.Id}/documents", Pdf());

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.Equal(before, api.Ingestion.SendCount);
    }

    [Fact]
    public async Task Given_bond_pending_When_sending_document_to_child_Then_404()
    {
        // Given
        var guardian = await UserFactory.Responsavel(api);
        var created = await (await guardian.Client.PostAsync("/api/v1/children", ChildFactory.Form("Criança Fictícia", "2020-03-14")))
            .Content.ReadFromJsonAsync<JsonElement>();

        // When
        var response = await guardian.Client.PostAsync($"/api/v1/children/{created.GetProperty("childId").GetGuid()}/documents", Pdf());

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Fact]
    public async Task Given_request_with_filename_header_When_sending_Then_filename_is_not_stored()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        api.Ingestion.Script(IngestionQueryFactory.Recebido);
        var content = Pdf();
        content.Headers.ContentDisposition = new ContentDispositionHeaderValue("attachment") { FileName = "laudo-ficticio-nome-unico.pdf" };

        // When
        var response = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/documents", content);

        // Then
        var id = (await response.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("documentId").GetGuid();
        Assert.DoesNotContain("laudo-ficticio-nome-unico", (await api.DocumentRowAsync(id)).AsText, StringComparison.Ordinal);
    }

    /// <summary>Fluxo de zeros com tamanho declarado, sem alocar o corpo inteiro.</summary>
    private sealed class ZeroStream(long length) : Stream
    {
        private long _position;

        public override bool CanRead => true;

        public override bool CanSeek => false;

        public override bool CanWrite => false;

        public override long Length => length;

        public override long Position { get => _position; set => throw new NotSupportedException(); }

        public override int Read(byte[] buffer, int offset, int count)
        {
            var n = (int)Math.Min(count, length - _position);
            Array.Clear(buffer, offset, n);
            _position += n;
            return n;
        }

        public override void Flush()
        {
        }

        public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();

        public override void SetLength(long value) => throw new NotSupportedException();

        public override void Write(byte[] buffer, int offset, int count) => throw new NotSupportedException();
    }
}
