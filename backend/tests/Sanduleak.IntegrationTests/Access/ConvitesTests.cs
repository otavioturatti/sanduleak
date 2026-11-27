using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Access;

[Collection(ApiCompartilhada.Name)]
public sealed class ConvitesTests(SanduleakApiFactory api)
{
    private sealed record Invite(TestChild Child, string Email, string Token);

    private async Task<Invite> InviteAsync(string tipoUsuario = "profissional", string nivel = "tudo")
    {
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var email = UserFactory.NewEmail();
        var response = await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = email, tipoContato = "email", tipoUsuario, nivel });
        Assert.Equal(HttpStatusCode.Created, response.StatusCode);
        return new Invite(child, email, api.LastInviteToken(email));
    }

    private static Task<HttpResponseMessage> AcceptAsync(
        HttpClient client, Invite invite, string? codigo, string? email = null, string? celular = null, string? codigoDoOutroContato = null) =>
        client.PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new
        {
            codigo,
            nome = "Pessoa Fictícia",
            email = email ?? invite.Email,
            celular = celular ?? UserFactory.NewPhone(),
            deviceId = "aparelho-convite",
            codigoDoOutroContato,
        });

    /// <summary>Aceite completo de conta nova: passo 1, código do convite e código do celular digitado.</summary>
    private async Task AcceptedAsync(HttpClient client, Invite invite)
    {
        var phone = UserFactory.NewPhone();
        Assert.Equal(HttpStatusCode.Accepted, (await client.PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email })).StatusCode);
        var code = api.LastCode(invite.Email);
        Assert.Equal(HttpStatusCode.Accepted, (await AcceptAsync(client, invite, code, celular: phone)).StatusCode);
        Assert.Equal(HttpStatusCode.NoContent,
            (await AcceptAsync(client, invite, code, celular: phone, codigoDoOutroContato: api.LastCode(phone))).StatusCode);
    }

    [Fact]
    public async Task Given_invite_When_accepted_with_both_codes_Then_user_of_type_created_with_proven_phone_and_grant_active()
    {
        // Given
        var invite = await InviteAsync("escola", "essencial");
        var client = api.CreateApiClient();
        var phone = UserFactory.NewPhone();
        Assert.Equal(HttpStatusCode.Accepted, (await client.PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email })).StatusCode);
        var code = api.LastCode(invite.Email);
        Assert.Equal(HttpStatusCode.Accepted, (await AcceptAsync(client, invite, code, celular: phone)).StatusCode);

        // When
        var response = await AcceptAsync(client, invite, code, celular: phone, codigoDoOutroContato: api.LastCode(phone));

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        var mine = await client.GetFromJsonAsync<JsonElement>("/api/v1/me/children");
        var seen = Assert.Single(mine.GetProperty("items").EnumerateArray());
        Assert.Equal(invite.Child.Id.Value, seen.GetProperty("childId").GetGuid());
        Assert.Equal("escola", seen.GetProperty("perfil").GetString());
        Assert.Equal(phone, await PhoneOfAsync(invite.Email));
    }

    [Fact]
    public async Task Given_email_bound_invite_When_accepting_with_unproven_phone_Then_202_code_goes_to_that_phone_and_no_account_yet()
    {
        // Given (achado R1-1: a conta nascia com o celular digitado, que nunca recebeu nada, e os códigos de entrada iam a ele)
        var invite = await InviteAsync();
        var client = api.CreateApiClient();
        await client.PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email });
        var phone = UserFactory.NewPhone();

        // When
        var response = await AcceptAsync(client, invite, api.LastCode(invite.Email), celular: phone);

        // Then
        Assert.Equal(HttpStatusCode.Accepted, response.StatusCode);
        var body = await response.Content.ReadFromJsonAsync<JsonElement>();
        Assert.True(body.GetProperty("precisaCodigo").GetBoolean());
        Assert.Equal("sms", body.GetProperty("canal").GetString());
        var sms = api.Notifications.LastTo(phone);
        Assert.Equal(Channel.Sms, sms.Channel);
        Assert.Matches(@"\b\d{6}\b", sms.Text);
        Assert.False(response.Headers.Contains("Set-Cookie"));
        Assert.Null(await PhoneOfAsync(invite.Email));
        var grants = await invite.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{invite.Child.Id}/grants");
        Assert.Empty(grants.GetProperty("items").EnumerateArray());
    }

    [Fact]
    public async Task Given_phone_bound_invite_When_accepting_with_unregistered_email_Then_202_code_goes_to_that_email_and_no_account_yet()
    {
        // Given (achado R1-1: quem tinha o celular do convite prendia um e-mail alheio sem conta)
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var phone = UserFactory.NewPhone();
        await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = phone, tipoContato = "celular", tipoUsuario = "profissional", nivel = "tudo" });
        var token = api.LastInviteToken(phone);
        var client = api.CreateApiClient();
        await client.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new { contato = phone });
        var typedEmail = UserFactory.NewEmail();

        // When
        var response = await client.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new
        {
            codigo = api.LastCode(phone),
            nome = "Pessoa Fictícia",
            email = typedEmail,
            celular = phone,
            deviceId = "aparelho-convite",
        });

        // Then
        Assert.Equal(HttpStatusCode.Accepted, response.StatusCode);
        Assert.Equal("email", (await response.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("canal").GetString());
        Assert.Equal(Channel.Email, api.Notifications.LastTo(typedEmail).Channel);
        Assert.False(response.Headers.Contains("Set-Cookie"));
        Assert.Null(await PhoneOfAsync(typedEmail));
    }

    [Fact]
    public async Task Given_code_sent_to_one_phone_When_accepting_with_another_phone_Then_400_and_no_account()
    {
        // Given: o código do outro contato fica preso ao contato que o recebeu.
        var invite = await InviteAsync();
        var client = api.CreateApiClient();
        await client.PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email });
        var code = api.LastCode(invite.Email);
        var phone = UserFactory.NewPhone();
        await AcceptAsync(client, invite, code, celular: phone);

        // When
        var response = await AcceptAsync(client, invite, code, celular: UserFactory.NewPhone(), codigoDoOutroContato: api.LastCode(phone));

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.False(response.Headers.Contains("Set-Cookie"));
        Assert.Null(await PhoneOfAsync(invite.Email));
    }

    [Fact]
    public async Task Given_five_wrong_codes_for_the_other_contact_When_sending_the_right_one_Then_400_and_no_account()
    {
        // Given: os erros do segundo código somam nos mesmos 5 do convite (um IP por pedido, como no teste de 5 erros).
        var invite = await InviteAsync();
        var ip = 0;
        HttpClient Fresh() => api.CreateApiClient(ip: $"10.8.{Random.Shared.Next(255)}.{++ip}");
        await Fresh().PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email });
        var code = api.LastCode(invite.Email);
        var phone = UserFactory.NewPhone();
        await AcceptAsync(Fresh(), invite, code, celular: phone);
        var right = api.LastCode(phone);
        var wrong = right == "000000" ? "111111" : "000000";
        for (var i = 0; i < 5; i++)
        {
            Assert.Equal(HttpStatusCode.BadRequest,
                (await AcceptAsync(Fresh(), invite, code, celular: phone, codigoDoOutroContato: wrong)).StatusCode);
        }

        // When
        var response = await AcceptAsync(Fresh(), invite, code, celular: phone, codigoDoOutroContato: right);

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Null(await PhoneOfAsync(invite.Email));
    }

    [Fact]
    public async Task Given_phone_bound_invite_When_accepting_with_email_of_existing_professional_Then_409_no_session_no_grant()
    {
        // Given (revisão final, Critical 1: quem tem o celular preso ao convite não entra na conta de outra pessoa)
        var victim = await UserFactory.Profissional(api);
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var phone = UserFactory.NewPhone();
        var created = await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = phone, tipoContato = "celular", tipoUsuario = "profissional", nivel = "tudo" });
        Assert.Equal(HttpStatusCode.Created, created.StatusCode);
        var token = api.LastInviteToken(phone);
        var attacker = api.CreateApiClient();
        await attacker.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new { contato = phone });

        // When
        var response = await attacker.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new
        {
            codigo = api.LastCode(phone),
            nome = "Pessoa Fictícia",
            email = victim.Email,
            celular = phone,
            deviceId = "aparelho-atacante",
        });

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        Assert.False(response.Headers.Contains("Set-Cookie"));
        Assert.Equal(HttpStatusCode.Unauthorized, (await attacker.GetAsync("/api/v1/me/children")).StatusCode);
        var grants = await child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{child.Id}/grants");
        Assert.Empty(grants.GetProperty("items").EnumerateArray());
    }

    [Fact]
    public async Task Given_existing_professional_logged_in_When_accepting_invite_to_own_email_Then_204_and_grant()
    {
        // Given (a conta que já existe aceita com a própria sessão aberta)
        var professional = await UserFactory.Profissional(api);
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = professional.Email, tipoContato = "email", tipoUsuario = "profissional", nivel = "tudo" });
        var token = api.LastInviteToken(professional.Email);
        await professional.Client.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new { contato = professional.Email });

        // When
        var response = await professional.Client.PostAsJsonAsync($"/api/v1/invites/{token}/accept", new
        {
            codigo = api.LastCode(professional.Email),
            nome = "Pessoa Fictícia",
            email = professional.Email,
            celular = professional.Phone,
            deviceId = UserFactory.TestDevice,
        });

        // Then
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        Assert.Equal(HttpStatusCode.OK, (await professional.Client.GetAsync($"/api/v1/children/{child.Id}/exams")).StatusCode);
    }

    [Fact]
    public async Task Given_5_wrong_codes_When_asking_new_code_and_using_it_Then_still_400()
    {
        // Given (revisão final, Important 6: pedir outro código não zera as tentativas do convite)
        // (um IP por pedido, como faria quem tenta de vários lugares: o limite por IP não entra na conta)
        var invite = await InviteAsync();
        var ip = 0;
        HttpClient Fresh() => api.CreateApiClient(ip: $"10.9.{Random.Shared.Next(255)}.{++ip}");
        await Fresh().PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email });
        for (var i = 0; i < 5; i++)
        {
            Assert.Equal(HttpStatusCode.BadRequest, (await AcceptAsync(Fresh(), invite, "000000")).StatusCode);
        }

        await Fresh().PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email });

        // When
        var response = await AcceptAsync(Fresh(), invite, api.LastCode(invite.Email));

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        var grants = await invite.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{invite.Child.Id}/grants");
        Assert.Empty(grants.GetProperty("items").EnumerateArray());
    }

    [Fact]
    public async Task Given_invite_forwarded_When_accepted_without_code_from_bound_contact_Then_400_and_no_grant()
    {
        // Given: quem recebeu o link encaminhado não recebe o código, que vai ao contato informado pela família.
        var invite = await InviteAsync();
        var forwarded = api.CreateApiClient();
        await forwarded.PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email });

        // When
        var response = await AcceptAsync(forwarded, invite, "123456", email: UserFactory.NewEmail());

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.False(response.Headers.Contains("Set-Cookie"));
        var grants = await invite.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{invite.Child.Id}/grants");
        Assert.Empty(grants.GetProperty("items").EnumerateArray());
    }

    [Fact]
    public async Task Given_right_code_but_other_email_When_accepting_Then_400_and_no_grant()
    {
        // Given
        var invite = await InviteAsync();
        var client = api.CreateApiClient();
        await client.PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email });

        // When
        var response = await AcceptAsync(client, invite, api.LastCode(invite.Email), email: UserFactory.NewEmail());

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        var grants = await invite.Child.Guardian.Client.GetFromJsonAsync<JsonElement>($"/api/v1/children/{invite.Child.Id}/grants");
        Assert.Empty(grants.GetProperty("items").EnumerateArray());
    }

    [Fact]
    public async Task Given_invite_used_When_accepting_again_Then_400()
    {
        // Given
        var invite = await InviteAsync();
        await AcceptedAsync(api.CreateApiClient(), invite);

        // When
        var again = await api.CreateApiClient().PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, again.StatusCode);
    }

    [Fact]
    public async Task Given_invite_older_than_7_days_When_accepting_Then_400()
    {
        // Given
        var invite = await InviteAsync();
        api.Clock.Advance(TimeSpan.FromDays(7) + TimeSpan.FromMinutes(1));

        // When
        var response = await api.CreateApiClient().PostAsJsonAsync($"/api/v1/invites/{invite.Token}/accept", new { contato = invite.Email });

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Given_invite_email_text_When_rendered_Then_has_no_child_name()
    {
        // Given
        var invite = await InviteAsync();

        // When
        var message = api.Notifications.LastTo(invite.Email);

        // Then
        Assert.Equal(Channel.Email, message.Channel);
        Assert.DoesNotContain("Criança Fictícia", message.Text, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("#c=", message.Text, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Given_professional_When_inviting_Then_404()
    {
        // Given
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var professional = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(child.Id, professional.Id, "tudo");

        // When
        var response = await professional.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/invites",
            new { contato = UserFactory.NewEmail(), tipoContato = "email", tipoUsuario = "profissional", nivel = "tudo" });

        // Then
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }

    /// <summary>O celular da conta do e-mail, ou nulo quando a conta não existe.</summary>
    private async Task<string?> PhoneOfAsync(string email)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select phone from identity.users where email = @e", conn);
        cmd.Parameters.AddWithValue("e", email);
        return (string?)await cmd.ExecuteScalarAsync();
    }
}
