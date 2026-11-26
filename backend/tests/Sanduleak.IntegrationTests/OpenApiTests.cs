using System.Net.Http.Json;
using System.Text.Json;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests;

[Collection(ApiCompartilhada.Name)]
public sealed class OpenApiTests(SanduleakApiFactory api)
{
    private static readonly string[] Plano1 =
    [
        "post /api/v1/auth/link", "post /api/v1/auth/link/confirm", "post /api/v1/auth/logout",
        "get /api/v1/me/children", "post /api/v1/children", "post /api/v1/children/{childId}/documents",
        "get /api/v1/documents/{documentId}", "get /api/v1/documents/{documentId}/pages/{n}",
        "get /api/v1/documents/{documentId}/readings", "post /api/v1/readings/{readingId}/decision",
        "post /api/v1/documents/{documentId}/pages/{n}/confirm", "get /api/v1/children/{childId}/exams",
        "get /api/v1/children/{childId}/exams/{code}/series",
    ];

    // Seção 16 da v3 (Sanduleak-Project/arquitetura/estrutura-backend.html), além das do Plano 1, mais os dois acréscimos
    // do desenho: abrir o link de visita e ver a prova na fila do time.
    private static readonly string[] Secao16 =
    [
        "post /api/v1/auth/device/confirm", "post /api/v1/auth/step-up", "post /api/v1/auth/channel", "get /api/v1/me/personal-code",
        "post /api/v1/children/{childId}/guardians", "get /api/v1/children/{childId}/about", "post /api/v1/children/{childId}/about",
        "get /api/v1/children/{childId}/grants", "post /api/v1/children/{childId}/grants",
        "patch /api/v1/children/{childId}/grants/{grantId}", "delete /api/v1/children/{childId}/grants/{grantId}",
        "post /api/v1/children/{childId}/invites", "post /api/v1/invites/{token}/accept",
        "post /api/v1/children/{childId}/visit-links", "delete /api/v1/children/{childId}/visit-links",
        "post /api/v1/documents/{documentId}/release", "get /api/v1/children/{childId}/timeline",
        "get /api/v1/children/{childId}/alerts", "post /api/v1/children/{childId}/alerts",
        "post /api/v1/alerts/{alertId}/ack", "post /api/v1/alerts/{alertId}/close",
        "get /api/v1/children/{childId}/school", "post /api/v1/children/{childId}/observations",
        "get /api/v1/children/{childId}/audit", "get /api/v1/review/queue", "post /api/v1/review/{itemId}/decision",
        "get /api/v1/children/{childId}/downloads/timeline.pdf", "get /api/v1/documents/{documentId}/download",
        "post /api/v1/documents/{documentId}/manual", "post /api/v1/documents/{documentId}/validate",
        "post /api/v1/visit-links/{token}/open", "get /api/v1/review/{itemId}/evidence",
    ];

    [Fact]
    public async Task Given_running_api_When_getting_openapi_Then_contains_every_route_of_section_16_and_the_two_additions()
    {
        // When
        var doc = await api.CreateApiClient().GetFromJsonAsync<JsonElement>("/openapi/v1.json");

        // Then
        var routes = doc.GetProperty("paths").EnumerateObject()
            .SelectMany(p => p.Value.EnumerateObject().Select(m => $"{m.Name} {p.Name}"))
            .ToHashSet();
        Assert.Subset(routes, Secao16.ToHashSet());
    }

    [Fact]
    public async Task Given_running_api_When_getting_openapi_Then_contains_every_route_of_plan_1_and_no_original_download_route()
    {
        // When
        var doc = await api.CreateApiClient().GetFromJsonAsync<JsonElement>("/openapi/v1.json");

        // Then
        var routes = doc.GetProperty("paths").EnumerateObject()
            .SelectMany(p => p.Value.EnumerateObject().Select(m => $"{m.Name} {p.Name}"))
            .ToHashSet();
        Assert.Subset(routes, Plano1.ToHashSet());
        Assert.DoesNotContain(routes, r => r.Contains("original", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public async Task Given_any_response_When_inspecting_headers_Then_server_version_is_hidden()
    {
        var response = await api.CreateApiClient().GetAsync("/openapi/v1.json");

        Assert.False(response.Headers.Contains("Server"));
    }
}
