using System.Net;
using System.Net.Http.Json;
using Npgsql;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Identity;

/// <summary>
/// Troca de canal em dois passos (achado R1-1 da validação): o primeiro pedido manda um código ao contato novo e não grava
/// nada; o segundo confere o código e só então grava. Cada pedido sai de um IP diferente: o limite por IP não esconde o
/// limite por código.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class TrocarCanalTests(SanduleakApiFactory api)
{
    [Fact]
    public async Task Given_code_sent_to_new_phone_When_confirmed_Then_new_phone_saved_old_contact_notified_and_downloads_locked_24h()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        var newPhone = UserFactory.NewPhone();
        var ask = await TrocaDeCanal.PostAsync(user, "celular", newPhone);

        // When
        var response = await TrocaDeCanal.PostAsync(user, "celular", newPhone, api.LastCode(newPhone));

        // Then
        Assert.Equal(HttpStatusCode.Accepted, ask.StatusCode);
        Assert.Equal(HttpStatusCode.NoContent, response.StatusCode);
        var (phone, lockedUntil) = await RowAsync(user.Id.Value);
        Assert.Equal(newPhone, phone);
        Assert.Equal(api.Clock.GetUtcNow().AddHours(24), lockedUntil);
        var notice = api.Notifications.LastTo(user.Phone);
        Assert.Equal(Channel.Sms, notice.Channel);
        Assert.Equal(CanalTrocado, notice.Text);
    }

    [Fact]
    public async Task Given_change_to_unregistered_email_asked_without_code_When_owner_of_email_logs_in_Then_email_kept_and_login_code_goes_to_owner_phone()
    {
        // Given (achado R1-1: o e-mail novo era gravado sem prova e o código de entrada do dono ia ao celular de quem o prendeu)
        var account = await UserFactory.Responsavel(api);
        var unclaimed = UserFactory.NewEmail();
        var ownerPhone = UserFactory.NewPhone();
        var ask = await TrocaDeCanal.PostAsync(account, "email", unclaimed);
        var codeToNewEmail = api.Notifications.LastTo(unclaimed);
        var smsToAccountBefore = CountTo(account.Phone);

        // When: o dono do e-mail entra por link num aparelho novo.
        var owner = api.CreateApiClient();
        await owner.PostAsJsonAsync("/api/v1/auth/link", new { email = unclaimed, celular = ownerPhone });
        var token = api.LastLoginToken(unclaimed);
        await owner.PostAsJsonAsync("/api/v1/auth/link/confirm", new { token, deviceId = "aparelho-dono" });
        var device = await owner.PostAsJsonAsync("/api/v1/auth/device/confirm",
            new { token, deviceId = "aparelho-dono", codigo = api.LastCode(ownerPhone) });

        // Then: o pedido só mandou o código ao e-mail novo; a conta continua com o e-mail antigo, sem aviso nem trava.
        Assert.Equal(HttpStatusCode.Accepted, ask.StatusCode);
        Assert.Equal(Channel.Email, codeToNewEmail.Channel);
        Assert.Matches(@"\b\d{6}\b", codeToNewEmail.Text);
        Assert.Equal(account.Email, await EmailOfAsync(account.Id.Value));
        Assert.Null((await RowAsync(account.Id.Value)).LockedUntil);
        Assert.DoesNotContain(api.Notifications.Sent, m => m.To == account.Email && m.Text == CanalTrocado);

        // Then: a entrada do dono usa o celular dele, e a conta nova é dele.
        Assert.Equal(HttpStatusCode.NoContent, device.StatusCode);
        Assert.Equal(smsToAccountBefore, CountTo(account.Phone));
        Assert.NotEqual(account.Id, await api.UserIdAsync(unclaimed));
    }

    [Fact]
    public async Task Given_code_sent_to_one_email_When_confirming_another_email_with_it_Then_400_and_email_kept()
    {
        // Given: o código fica preso ao contato que o recebeu.
        var user = await UserFactory.Responsavel(api);
        var mine = UserFactory.NewEmail();
        await TrocaDeCanal.PostAsync(user, "email", mine);

        // When
        var response = await TrocaDeCanal.PostAsync(user, "email", UserFactory.NewEmail(), api.LastCode(mine));

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Equal(user.Email, await EmailOfAsync(user.Id.Value));
    }

    [Fact]
    public async Task Given_five_wrong_change_codes_When_asking_new_code_and_sending_the_right_one_Then_no_new_code_and_400()
    {
        // Given: cinco erros; pedir de novo não devolve as tentativas enquanto o código não vence.
        var user = await UserFactory.Responsavel(api);
        var newPhone = UserFactory.NewPhone();
        await TrocaDeCanal.PostAsync(user, "celular", newPhone);
        var right = api.LastCode(newPhone);
        var wrong = right == "000000" ? "111111" : "000000";
        for (var i = 0; i < 5; i++)
        {
            Assert.Equal(HttpStatusCode.BadRequest, (await TrocaDeCanal.PostAsync(user, "celular", newPhone, wrong)).StatusCode);
        }

        var smsBefore = CountTo(newPhone);

        // When
        var ask = await TrocaDeCanal.PostAsync(user, "celular", newPhone);
        var response = await TrocaDeCanal.PostAsync(user, "celular", newPhone, right);

        // Then
        Assert.Equal(HttpStatusCode.Accepted, ask.StatusCode);
        Assert.Equal(smsBefore, CountTo(newPhone));
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Equal(user.Phone, (await RowAsync(user.Id.Value)).Phone);
    }

    [Fact]
    public async Task Given_change_code_older_than_10_minutes_When_confirming_Then_400_and_phone_kept()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        var newPhone = UserFactory.NewPhone();
        await TrocaDeCanal.PostAsync(user, "celular", newPhone);
        api.Clock.Advance(TimeSpan.FromMinutes(10) + TimeSpan.FromSeconds(1));

        // When
        var response = await TrocaDeCanal.PostAsync(user, "celular", newPhone, api.LastCode(newPhone));

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        Assert.Equal(user.Phone, (await RowAsync(user.Id.Value)).Phone);
    }

    [Fact]
    public async Task Given_email_taken_by_other_account_after_code_sent_When_confirming_Then_409_and_email_kept()
    {
        // Given: o código saiu, e antes da confirmação o dono do e-mail criou a conta dele.
        var user = await UserFactory.Responsavel(api);
        var email = UserFactory.NewEmail();
        await TrocaDeCanal.PostAsync(user, "email", email);
        var code = api.LastCode(email);
        await api.LoginAsync(email, UserFactory.NewPhone());

        // When
        var response = await TrocaDeCanal.PostAsync(user, "email", email, code);

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        Assert.Equal(user.Email, await EmailOfAsync(user.Id.Value));
    }

    [Fact]
    public async Task Given_new_value_already_used_by_other_user_When_changing_Then_409_and_nothing_changed()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        var other = await UserFactory.Responsavel(api);
        var toOtherBefore = CountTo(other.Email);

        // When
        var response = await TrocaDeCanal.PostAsync(user, "email", other.Email);

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        var (phone, lockedUntil) = await RowAsync(user.Id.Value);
        Assert.Equal(user.Phone, phone);
        Assert.Null(lockedUntil);
        Assert.Equal(toOtherBefore, CountTo(other.Email));
    }

    [Theory]
    [InlineData("celular", "12345")]
    [InlineData("email", "sem-arroba")]
    [InlineData("fax", "+5534999990000")]
    public async Task Given_invalid_value_or_channel_When_changing_Then_400(string canal, string novoValor)
    {
        // Given
        var user = await UserFactory.Responsavel(api);

        // When
        var response = await TrocaDeCanal.PostAsync(user, canal, novoValor);

        // Then
        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
    }

    [Fact]
    public async Task Given_email_changed_today_When_changing_phone_Then_409_and_phone_kept()
    {
        // Given (revisão final, Important 1: uma sessão sozinha não troca os dois canais e toma a conta)
        var user = await UserFactory.Responsavel(api);
        await api.ChangeChannelAsync(user, "email", UserFactory.NewEmail());

        // When
        var response = await TrocaDeCanal.PostAsync(user, "celular", UserFactory.NewPhone());

        // Then
        Assert.Equal(HttpStatusCode.Conflict, response.StatusCode);
        Assert.Equal(user.Phone, (await RowAsync(user.Id.Value)).Phone);
    }

    private static string CanalTrocado => Templates.Render(NotificationTemplate.CanalTrocado, new Dictionary<string, string>());

    private int CountTo(string contact) => api.Notifications.Sent.Count(m => m.To == contact);

    private async Task<string?> EmailOfAsync(Guid user)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("select email from identity.users where id = @u", conn);
        cmd.Parameters.AddWithValue("u", user);
        return (string?)await cmd.ExecuteScalarAsync();
    }

    private async Task<(string Phone, DateTimeOffset? LockedUntil)> RowAsync(Guid user)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand("""
            select u.phone, (select max(c.downloads_locked_until) from identity.channel_changes c where c.user_id = u.id)
            from identity.users u where u.id = @u
            """, conn);
        cmd.Parameters.AddWithValue("u", user);
        await using var r = await cmd.ExecuteReaderAsync();
        await r.ReadAsync();
        return (r.GetString(0), r.IsDBNull(1) ? null : r.GetFieldValue<DateTimeOffset>(1));
    }
}

/// <summary>Pedidos de troca de canal para os testes de rota (este arquivo e os downloads usam).</summary>
public static class TrocaDeCanal
{
    /// <summary>POST /auth/channel com a sessão da pessoa, de um IP novo a cada pedido. Sem código, pede o código.</summary>
    public static async Task<HttpResponseMessage> PostAsync(TestUser user, string canal, string novoValor, string? codigo = null)
    {
        ArgumentNullException.ThrowIfNull(user);
        using var request = new HttpRequestMessage(HttpMethod.Post, "/api/v1/auth/channel")
        {
            Content = codigo is null ? JsonContent.Create(new { canal, novoValor }) : JsonContent.Create(new { canal, novoValor, codigo }),
        };
        request.Headers.Add(SanduleakApiFactory.TestIpHeader,
            $"10.{Random.Shared.Next(0, 255)}.{Random.Shared.Next(0, 255)}.{Random.Shared.Next(1, 255)}");
        return await user.Client.SendAsync(request);
    }

    /// <summary>Troca confirmada: pede o código ao contato novo e confere (o aviso falso traz o código).</summary>
    public static async Task ChangeChannelAsync(this SanduleakApiFactory api, TestUser user, string canal, string novoValor)
    {
        ArgumentNullException.ThrowIfNull(api);
        Assert.Equal(HttpStatusCode.Accepted, (await PostAsync(user, canal, novoValor)).StatusCode);
        Assert.Equal(HttpStatusCode.NoContent, (await PostAsync(user, canal, novoValor, api.LastCode(novoValor))).StatusCode);
    }
}
