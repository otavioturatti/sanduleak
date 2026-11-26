using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.Core.Modules.Review;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Children;

[Collection(ApiCompartilhada.Name)]
public sealed class SegundoResponsavelTests(SanduleakApiFactory api)
{
    private static MultipartFormDataContent GuardianForm(string email, string celular, byte[]? certidao = null)
    {
        var form = new MultipartFormDataContent
        {
            { new StringContent(email), "email" },
            { new StringContent(celular), "celular" },
        };
        foreach (var (field, bytes) in new[] { ("certidao", certidao ?? ChildFactory.FakePng), ("documentoResponsavel", ChildFactory.FakePng) })
        {
            var file = new ByteArrayContent(bytes);
            file.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
            form.Add(file, field, field + ".png");
        }

        return form;
    }

    private async Task<long> GuardianRowsAsync(TestChild child)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select count(*) from children.guardians where child_id = @c and removed_at is null", conn);
        cmd.Parameters.AddWithValue("c", child.Id.Value);
        return (long)(await cmd.ExecuteScalarAsync())!;
    }

    [Fact]
    public async Task Given_second_guardian_pending_When_calling_child_Then_404_until_bond_approved()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var (email, phone) = (UserFactory.NewEmail(), UserFactory.NewPhone());
        var response = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/guardians", GuardianForm(email, phone));
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        Assert.Equal("pendente", (await response.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("vinculo").GetString());
        var second = await api.LoginAsync(email, phone);

        // When
        var before = await second.GetAsync($"/api/v1/children/{child.Id}/exams");
        await BondApproval.ApproveAsync(api.Database.ReviewConnection, child.Id, "conferência local de teste", CancellationToken.None);
        var after = await second.GetAsync($"/api/v1/children/{child.Id}/grants");

        // Then
        Assert.Equal(HttpStatusCode.NotFound, before.StatusCode);
        Assert.Equal(HttpStatusCode.OK, after.StatusCode);
    }

    [Fact]
    public async Task Given_proof_not_pdf_jpeg_or_png_When_adding_guardian_Then_400_and_no_guardian_row()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));

        // When
        var response = await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/guardians",
            GuardianForm(UserFactory.NewEmail(), UserFactory.NewPhone(), "GIF89a não é aceito"u8.ToArray()));

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Equal(1, await GuardianRowsAsync(child));
    }

    [Fact]
    public async Task Given_both_guardians_When_trying_to_remove_other_Then_no_route_and_both_remain()
    {
        // Given (Foco 5: um responsável não remove o outro pela plataforma, D70)
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var (email, phone) = (UserFactory.NewEmail(), UserFactory.NewPhone());
        await child.Guardian.Client.PostAsync($"/api/v1/children/{child.Id}/guardians", GuardianForm(email, phone));
        await BondApproval.ApproveAsync(api.Database.ReviewConnection, child.Id, "conferência local de teste", CancellationToken.None);
        var second = await api.UserIdAsync(email);

        // When
        var response = await child.Guardian.Client.DeleteAsync($"/api/v1/children/{child.Id}/guardians/{second.Value}");

        // Then
        Assert.Contains(response.StatusCode, new[] { HttpStatusCode.NotFound, HttpStatusCode.MethodNotAllowed });
        Assert.Equal(2, await GuardianRowsAsync(child));
    }

    [Fact]
    public async Task Given_two_about_posts_When_getting_Then_newest_and_old_kept()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        Assert.Equal(HttpStatusCode.Created,
            (await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/about", new { conteudo = "Gosta de música." })).StatusCode);
        await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/about", new { conteudo = "Gosta de música e de desenho." });

        // When
        var about = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/about");

        // Then
        Assert.Equal("Gosta de música e de desenho.", about.GetProperty("conteudo").GetString());
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(
            "select count(*), count(supersedes_id) from children.about_versions where child_id = @c", conn);
        cmd.Parameters.AddWithValue("c", child.Id.Value);
        await using var r = await cmd.ExecuteReaderAsync();
        await r.ReadAsync();
        Assert.Equal((2L, 1L), (r.GetInt64(0), r.GetInt64(1)));
    }

    [Fact]
    public async Task Given_about_over_4000_chars_When_posting_Then_400()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));

        // When
        var response = await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/about", new { conteudo = new string('a', 4001) });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Given_professional_When_posting_about_Then_404_and_can_read_it()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/about", new { conteudo = "Gosta de música." });
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(child.Id, professional.Id, "essencial");

        // When
        var post = await professional.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/about", new { conteudo = "Outro texto." });

        // Then
        Assert.Equal(HttpStatusCode.NotFound, post.StatusCode);
        var about = await professional.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/about");
        Assert.Equal("Gosta de música.", about.GetProperty("conteudo").GetString());
    }
}
