using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Review;

/// <summary>Quando o time decide o vínculo ou o selo, o interessado entra na fila de avisos (sem dado clínico).</summary>
[Collection(ApiCompartilhada.Name)]
public sealed class DecidirItemAvisoTests(SanduleakApiFactory api)
{
    private Task<TestUser> RevisorAsync() => UserFactory.OfKind(api, "revisor");

    private static async Task<JsonElement> ItemAsync(TestUser revisor, string tipo, Sanduleak.Core.Shared.UserId subject)
    {
        var page = await revisor.Client.GetFromJsonAsync<JsonElement>($"/api/v1/review/queue?tipo={tipo}");
        foreach (var item in page.GetProperty("items").EnumerateArray())
        {
            if (item.GetProperty("subjectId").GetGuid() == subject.Value)
            {
                return item;
            }
        }

        throw new InvalidOperationException("item não está na fila");
    }

    private async Task<int> PendingOutboxCountAsync(Guid user)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(
            "select count(*) from notify.outbox where user_id = @u and template = 'solicitacao_decidida'", conn);
        cmd.Parameters.AddWithValue("u", user);
        return (int)(long)(await cmd.ExecuteScalarAsync())!;
    }

    [Fact]
    public async Task Given_bond_decided_When_approved_Then_guardian_gets_outbox_entry()
    {
        // Given
        var child = await ChildFactory.Pending(api, await UserFactory.Responsavel(api));
        var revisor = await RevisorAsync();
        var item = await ItemAsync(revisor, "vinculo", child.Guardian.Id);
        var before = await PendingOutboxCountAsync(child.Guardian.Id.Value);

        // When
        await revisor.Client.PostAsJsonAsync($"/api/v1/review/{item.GetProperty("itemId").GetGuid()}/decision",
            new { decisao = "aprovado", @base = "Certidão confere." });

        // Then
        Assert.Equal(1, await PendingOutboxCountAsync(child.Guardian.Id.Value) - before);
    }

    [Fact]
    public async Task Given_seal_decided_When_refused_Then_professional_gets_outbox_entry()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var email = UserFactory.NewEmail();
        var phone = UserFactory.NewPhone();
        await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = email, tipoContato = "email", tipoUsuario = "profissional", nivel = "tudo" });
        var token = api.LastInviteToken(email);
        var client = api.CreateApiClient();
        await client.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new { contato = email });
        // Conta nova (R1-1): o outro contato (celular) também recebe código, e a conta só nasce com os dois.
        await client.PostAsJsonAsync($"/api/v1/invites/{token}/accept",
            new { codigo = api.LastCode(email), nome = "Profissional Fictícia", email, celular = phone, deviceId = "aparelho-convite" });
        await client.PostAsJsonAsync($"/api/v1/invites/{token}/accept",
            new
            {
                codigo = api.LastCode(email),
                nome = "Profissional Fictícia",
                email,
                celular = phone,
                deviceId = "aparelho-convite",
                codigoDoOutroContato = api.LastCode(phone),
            });
        var professionalId = await api.UserIdAsync(email);
        var revisor = await RevisorAsync();
        var item = await ItemAsync(revisor, "selo", professionalId);
        var before = await PendingOutboxCountAsync(professionalId.Value);

        // When
        await revisor.Client.PostAsJsonAsync($"/api/v1/review/{item.GetProperty("itemId").GetGuid()}/decision",
            new { decisao = "recusado", @base = "Conselho não confirmado." });

        // Then
        Assert.Equal(1, await PendingOutboxCountAsync(professionalId.Value) - before);
    }
}
