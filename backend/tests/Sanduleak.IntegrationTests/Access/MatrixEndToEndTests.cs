using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.AspNetCore.Routing;
using Microsoft.Extensions.DependencyInjection;
using Npgsql;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Access.Policy;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;
using Q = Sanduleak.TestKit.IngestionQueryFactory;

namespace Sanduleak.IntegrationTests.Access;

/// <summary>
/// A matriz de ponta a ponta (D68, regra 5): cada perfil chama cada rota de criança dos Planos 1 e 2 na mesma criança.
/// "Não" na matriz tem de dar 404 com a negação na cadeia; qualquer outra célula tem de passar pelo filtro (o que a ação
/// faz depois, com corpo vazio, não importa aqui). A tabela de rotas é escrita à mão e conferida contra as rotas reais.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class MatrixEndToEndTests(SanduleakApiFactory api)
{
    private static readonly (string Method, string Pattern, ChildAction Action)[] Routes =
    [
        ("GET", "/api/v1/children/{childId:guid}/grants", ChildAction.ConcederERevogar),
        ("POST", "/api/v1/children/{childId:guid}/grants", ChildAction.ConcederERevogar),
        ("PATCH", "/api/v1/children/{childId:guid}/grants/{grantId:guid}", ChildAction.ConcederERevogar),
        ("DELETE", "/api/v1/children/{childId:guid}/grants/{grantId:guid}", ChildAction.ConcederERevogar),
        ("POST", "/api/v1/children/{childId:guid}/invites", ChildAction.ConcederERevogar),
        ("POST", "/api/v1/children/{childId:guid}/visit-links", ChildAction.ConcederERevogar),
        ("DELETE", "/api/v1/children/{childId:guid}/visit-links", ChildAction.ConcederERevogar),
        ("POST", "/api/v1/documents/{documentId:guid}/release", ChildAction.ConcederERevogar),
        ("POST", "/api/v1/children/{childId:guid}/guardians", ChildAction.ConcederERevogar),
        ("GET", "/api/v1/children/{childId:guid}/about", ChildAction.ResumoECartao),
        ("POST", "/api/v1/children/{childId:guid}/about", ChildAction.EditarSobreACrianca),
        ("POST", "/api/v1/children/{childId:guid}/documents", ChildAction.EnviarDocumento),
        ("GET", "/api/v1/documents/{documentId:guid}", ChildAction.ResumoECartao),
        ("GET", "/api/v1/documents/{documentId:guid}/pages/{n:int:range(1,100)}", ChildAction.CopiaLimpa),
        ("GET", "/api/v1/documents/{documentId:guid}/readings", ChildAction.LeiturasDoDocumento),
        ("POST", "/api/v1/readings/{readingId:guid}/decision", ChildAction.ConfirmarLeitura),
        ("POST", "/api/v1/documents/{documentId:guid}/pages/{n:int:range(1,100)}/confirm", ChildAction.ConfirmarLeitura),
        ("GET", "/api/v1/children/{childId:guid}/exams", ChildAction.CurvasDeExame),
        ("GET", "/api/v1/children/{childId:guid}/exams/{code}/series", ChildAction.CurvasDeExame),
        ("GET", "/api/v1/children/{childId:guid}/timeline", ChildAction.ResumoDosRelatorios),
        ("GET", "/api/v1/children/{childId:guid}/alerts", ChildAction.LerAlertas),
        ("POST", "/api/v1/children/{childId:guid}/alerts", ChildAction.EscreverAlerta),
        ("POST", "/api/v1/alerts/{alertId:guid}/ack", ChildAction.LerAlertas),
        ("POST", "/api/v1/alerts/{alertId:guid}/close", ChildAction.EscreverAlerta),
        ("GET", "/api/v1/children/{childId:guid}/school", ChildAction.VisaoDaEscola),
        ("POST", "/api/v1/children/{childId:guid}/observations", ChildAction.EscreverObservacao),
        ("GET", "/api/v1/children/{childId:guid}/audit", ChildAction.RegistroDeAcessos),
        ("POST", "/api/v1/documents/{documentId:guid}/manual", ChildAction.EnviarDocumento),
        ("POST", "/api/v1/documents/{documentId:guid}/validate", ChildAction.CurvasDeExame),
        ("POST", "/api/v1/documents/{documentId:guid}/discard", ChildAction.DescartarDocumento),
        ("GET", "/api/v1/children/{childId:guid}/exams/series", ChildAction.CurvasDeExame),
        ("GET", "/api/v1/documents/{documentId:guid}/download", ChildAction.Baixar),
        ("GET", "/api/v1/children/{childId:guid}/downloads/timeline.pdf", ChildAction.Baixar),
    ];

    private sealed record World(
        Guid Child, Guid Document, Guid Reading, Guid Alert, Guid CloseAlert, Guid SpareGrant, Dictionary<AccessProfile, TestUser> Users,
        TestUser Stranger, TestUser Revisor, string AccessSnapshot);

    private static readonly string[] ChildParams = ["{childId", "{documentId", "{readingId", "{alertId", "{grantId"];

    private static readonly HttpStatusCode[] NeverAfterFilter =
    [
        HttpStatusCode.Unauthorized, HttpStatusCode.Forbidden, HttpStatusCode.MethodNotAllowed,
        HttpStatusCode.UnsupportedMediaType, HttpStatusCode.TooManyRequests,
    ];

    private static readonly SemaphoreSlim Gate = new(1, 1);
    private static World? _world;

    public static TheoryData<AccessProfile, int> Cells()
    {
        var data = new TheoryData<AccessProfile, int>();
        foreach (var profile in Enum.GetValues<AccessProfile>())
        {
            for (var i = 0; i < Routes.Length; i++)
            {
                data.Add(profile, i);
            }
        }

        return data;
    }

    [Fact]
    public void Given_route_table_When_compared_to_app_routes_Then_every_child_route_listed_with_its_action()
    {
        // Given
        var actual = api.Services.GetRequiredService<EndpointDataSource>().Endpoints.OfType<RouteEndpoint>()
            .Select(e => (Endpoint: e, Meta: e.Metadata.GetMetadata<RequireChildMetadata>()))
            .Where(x => x.Meta is not null)
            .SelectMany(x => (x.Endpoint.Metadata.GetMetadata<Microsoft.AspNetCore.Routing.HttpMethodMetadata>()?.HttpMethods ?? [])
                .Select(m => $"{m} {x.Endpoint.RoutePattern.RawText!.TrimEnd('/')} {x.Meta!.Action}"))
            .Order().ToList();

        // When
        var expected = Routes.Select(r => $"{r.Method} {r.Pattern} {r.Action}").Order().ToList();

        // Then
        Assert.Equal(expected, actual);
    }

    public static TheoryData<int> AllRoutes() => [.. Enumerable.Range(0, Routes.Length)];

    [Fact]
    public void Given_app_routes_When_route_has_child_resource_Then_it_has_require_child()
    {
        // Given (D68, regra 5: rota de criança esquecida sem filtro não pode passar despercebida)
        var endpoints = api.Services.GetRequiredService<EndpointDataSource>().Endpoints.OfType<RouteEndpoint>();

        // When
        var unfiltered = endpoints
            .Where(e => ChildParams.Any(p => e.RoutePattern.RawText!.Contains(p, StringComparison.Ordinal))
                        && e.Metadata.GetMetadata<RequireChildMetadata>() is null)
            .Select(e => e.RoutePattern.RawText)
            .ToList();

        // Then
        Assert.Empty(unfiltered);
    }

    [Theory]
    [MemberData(nameof(AllRoutes))]
    public async Task Given_person_without_access_When_calling_each_route_Then_404_and_denial_recorded(int route)
    {
        // Given (prova, rota a rota, que o resolvedor acha a criança dona do recurso)
        var world = await WorldAsync();
        var (method, pattern, action) = Routes[route];
        var before = await DeniedEventsAsync(world.Child, world.Stranger.Id, action);

        // When
        var response = await SendAsync(world.Stranger, method, pattern, world);

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
        Assert.Equal(1, await DeniedEventsAsync(world.Child, world.Stranger.Id, action) - before);
    }

    [Theory]
    [MemberData(nameof(AllRoutes))]
    public async Task Given_revisor_When_calling_any_child_route_Then_404(int route)
    {
        // Given (Plano 3, Foco 1: o time confere vínculo e selo, nunca o histórico)
        var world = await WorldAsync();
        var (method, pattern, _) = Routes[route];

        // When
        var response = await SendAsync(world.Revisor, method, pattern, world);

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    [Theory]
    [MemberData(nameof(Cells))]
    public async Task Given_each_profile_and_each_route_of_plans_1_and_2_When_calling_Then_status_matches_matrix(AccessProfile profile, int route)
    {
        // Given
        var world = await WorldAsync();
        var (method, pattern, action) = Routes[route];
        var user = world.Users[profile];
        var denied = PermissionMatrix.For(profile, action) == Permission.Nao;
        var before = await DeniedEventsAsync(world.Child, user.Id, action);

        // When
        var response = await SendAsync(user, method, pattern, world);

        // Then
        var newDenials = await DeniedEventsAsync(world.Child, user.Id, action) - before;
        if (denied)
        {
            Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
            Assert.Equal(1, newDenials);
        }
        else
        {
            Assert.Equal(0, newDenials);
            // Rotas de download (com *): depois do filtro de criança vem o código do dia, que o mundo não confirmou.
            var strong = pattern.Contains("download", StringComparison.Ordinal);
            Assert.DoesNotContain(response.StatusCode, strong ? NeverAfterFilter.Except([HttpStatusCode.Forbidden]) : NeverAfterFilter);
            Assert.True((int)response.StatusCode < 500, $"{method} {pattern} como {profile}: {(int)response.StatusCode}");
        }

        // Nenhuma linha muda quem tem acesso: as outras linhas não dependem da ordem.
        Assert.Equal(world.AccessSnapshot, await AccessSnapshotAsync(world.Child, world.SpareGrant));
    }

    private static async Task<HttpResponseMessage> SendAsync(TestUser user, string method, string pattern, World world)
    {
        using var request = new HttpRequestMessage(new HttpMethod(method), Fill(pattern, world));
        if (pattern.EndsWith("/documents", StringComparison.Ordinal))
        {
            // A rota de envio só aceita application/pdf: outro tipo dá 415 no roteamento, antes do filtro, para qualquer um.
            request.Content = new ByteArrayContent(PdfFactory.Fictitious());
            request.Content.Headers.ContentType = new System.Net.Http.Headers.MediaTypeHeaderValue("application/pdf");
        }
        else if (method is "POST" or "PATCH")
        {
            request.Content = JsonContent.Create(new { });
        }

        return await user.Client.SendAsync(request);
    }

    /// <summary>Vínculos e concessões da criança, menos a concessão descartável das rotas de PATCH e DELETE.</summary>
    private async Task<string> AccessSnapshotAsync(Guid child, Guid spareGrant)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("""
            select coalesce((select string_agg(user_id || ':' || proof_result, ',' order by user_id)
                             from children.guardians where child_id = @c), '') || '|' ||
                   coalesce((select string_agg(grantee_id || ':' || level || ':' || (revoked_at is null), ',' order by grantee_id)
                             from access.grants where child_id = @c and id <> @spare), '')
            """, conn);
        cmd.Parameters.AddWithValue("c", child);
        cmd.Parameters.AddWithValue("spare", spareGrant);
        return (string)(await cmd.ExecuteScalarAsync())!;
    }

    private static string Fill(string pattern, World world) => pattern
        .Replace("{childId:guid}", world.Child.ToString(), StringComparison.Ordinal)
        .Replace("{documentId:guid}", world.Document.ToString(), StringComparison.Ordinal)
        .Replace("{readingId:guid}", world.Reading.ToString(), StringComparison.Ordinal)
        .Replace("{alertId:guid}/close", world.CloseAlert + "/close", StringComparison.Ordinal)
        .Replace("{alertId:guid}", world.Alert.ToString(), StringComparison.Ordinal)
        .Replace("{grantId:guid}", world.SpareGrant.ToString(), StringComparison.Ordinal)
        .Replace("{n:int:range(1,100)}", "1", StringComparison.Ordinal)
        .Replace("{code}", "hemoglobina", StringComparison.Ordinal);

    private async Task<long> DeniedEventsAsync(Guid child, UserId user, ChildAction action)
    {
        await using var conn = new NpgsqlConnection(api.Database.AuditReaderConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("""
            select count(*) from audit.events where child = @c and actor = @u and action = @a and result = 'negado'
            """, conn);
        cmd.Parameters.AddWithValue("c", child);
        cmd.Parameters.AddWithValue("u", user.Value);
        cmd.Parameters.AddWithValue("a", ChildActions.Code(action));
        return (long)(await cmd.ExecuteScalarAsync())!;
    }

    /// <summary>
    /// Uma criança com uma pessoa de cada perfil, uma pessoa sem acesso, um documento lido, uma leitura, um alerta para
    /// "ciente" e outro para "encerrar", e uma concessão descartável (de mais uma pessoa) para PATCH e DELETE. A concessão
    /// do visitante é sintética (sem visit_links): o DELETE de visit-links do responsável só cancela links reais.
    /// </summary>
    private async Task<World> WorldAsync()
    {
        await Gate.WaitAsync();
        try
        {
            if (_world is not null)
            {
                return _world;
            }

            var doc = await api.SendDocumentAsync(p => Q.Pronto(p, Q.Aceitar(1, "hemoglobina", 13.2m)));
            await api.PollAsync();
            var child = doc.Child;
            var data = new TestData(api.Database);
            var users = new Dictionary<AccessProfile, TestUser> { [AccessProfile.Responsavel] = child.Guardian };

            async Task<TestUser> WithGrantAsync(string kind, string level, string grantKind = "convite")
            {
                var user = await UserFactory.OfKind(api, kind);
                await data.GrantAsync(child.Id, user.Id, level, grantKind);
                return user;
            }

            users[AccessProfile.ProfissionalTudo] = await WithGrantAsync("profissional", "tudo");
            users[AccessProfile.ProfissionalEssencial] = await WithGrantAsync("profissional", "essencial");
            users[AccessProfile.Escola] = await WithGrantAsync("escola", "essencial");
            users[AccessProfile.Visitante] = await WithGrantAsync("visitante", "tudo", "visita");
            var revoked = await UserFactory.Profissional(api);
            await data.RevokeAsync(await data.GrantAsync(child.Id, revoked.Id, "tudo"));
            users[AccessProfile.Revogado] = revoked;
            var stranger = await UserFactory.Profissional(api);
            var spare = await UserFactory.Profissional(api);
            var spareGrant = (await data.GrantAsync(child.Id, spare.Id, "essencial")).Value;

            var readings = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/documents/{doc.Id}/readings");
            var reading = readings.GetProperty("paginas")[0].GetProperty("itens")[0].GetProperty("readingId").GetGuid();
            async Task<Guid> AlertAsync()
            {
                var alert = await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/alerts",
                    new { texto = "Alerta de teste.", destinatarios = "todos" });
                Assert.Equal(HttpStatusCode.Created, alert.StatusCode);
                return (await alert.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("alertId").GetGuid();
            }

            var ackAlert = await AlertAsync();
            var closeAlert = await AlertAsync();
            var revisor = await UserFactory.OfKind(api, "revisor");
            return _world = new World(child.Id.Value, doc.Id, reading, ackAlert, closeAlert, spareGrant, users, stranger, revisor,
                await AccessSnapshotAsync(child.Id.Value, spareGrant));
        }
        finally
        {
            Gate.Release();
        }
    }
}
