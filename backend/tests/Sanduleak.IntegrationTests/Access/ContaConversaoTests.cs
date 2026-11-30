using System.Net;
using System.Net.Http.Json;
using Npgsql;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Access;

/// <summary>
/// Conta travada por entrada sem convite: o primeiro login por link mágico nasce "responsavel" (D06). Aceitar um
/// convite depois converte essa conta para o tipo do convite, mas só se ela nunca teve criança vinculada como
/// responsável de verdade; com vínculo real, a conversão fica recusada (409 conta_de_outro_tipo), como antes.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class ContaConversaoTests(SanduleakApiFactory api)
{
    private async Task<string> KindAsync(string email)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select kind from identity.users where email = @e", conn);
        cmd.Parameters.AddWithValue("e", email);
        return (string)(await cmd.ExecuteScalarAsync())!;
    }

    /// <summary>
    /// Conta que já existe aceita com a própria sessão aberta (nunca por um navegador anônimo, que levaria a
    /// 409 "entre_na_conta"): por isso usa o cliente já autenticado da pessoa.
    /// </summary>
    private async Task<HttpResponseMessage> AcceptInviteAsync(TestChild child, TestUser person, string device)
    {
        await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = person.Email, tipoContato = "email", tipoUsuario = "profissional", nivel = "tudo" });
        var token = api.LastInviteToken(person.Email);
        await person.Client.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new { contato = person.Email });
        return await person.Client.PostAsJsonAsync($"/api/v1/invites/{token}/accept",
            new { codigo = api.LastCode(person.Email), nome = "Pessoa Fictícia", email = person.Email, celular = person.Phone, deviceId = device });
    }

    [Fact]
    public async Task Given_responsavel_account_without_any_child_When_accepting_professional_invite_Then_converts_and_204()
    {
        // Given: entrou pelo link mágico, mas nunca criou histórico de criança nenhuma.
        var person = await UserFactory.Responsavel(api);
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));

        // When
        var response = await AcceptInviteAsync(child, person, "aparelho-convite-1");

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        Assert.Equal("profissional", await KindAsync(person.Email));
        Assert.Contains("conta.converter_tipo:permitido", await api.AuditForTargetAsync(person.Id.Value));
    }

    [Fact]
    public async Task Given_responsavel_account_with_real_guardian_link_When_accepting_professional_invite_Then_409_and_kind_unchanged()
    {
        // Given: essa conta já é responsável de uma criança de verdade.
        var family = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var other = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));

        // When: alguém convida o e-mail da própria família para ser profissional de outra criança.
        var response = await AcceptInviteAsync(other, family.Guardian, "aparelho-convite-2");

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        Assert.Equal("responsavel", await KindAsync(family.Guardian.Email));
    }
}
