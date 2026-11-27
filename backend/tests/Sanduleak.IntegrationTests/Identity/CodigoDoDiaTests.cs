using System.Net;
using System.Net.Http.Json;
using Npgsql;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Identity;

/// <summary>
/// Código do dia (achado R1-6 da validação): pedir outro código não devolve as tentativas enquanto o anterior não venceu.
/// Esgotadas as 5, a sessão fica travada até a janela de 10 minutos vencer. Cada pedido sai de um IP diferente (como em
/// DeviceCodeTests): o limite por IP não esconde o limite por código.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class CodigoDoDiaTests(SanduleakApiFactory api)
{
    [Fact]
    public async Task Given_four_wrong_step_up_codes_When_asking_new_code_Then_new_sms_but_one_more_miss_locks_the_right_code()
    {
        // Given: quatro erros, e um pedido novo antes de a janela vencer.
        var user = await UserFactory.Responsavel(api);
        await StepUpAsync(user, null);
        await MissAsync(user, 4);
        var smsBefore = CountTo(user.Phone);
        var ask = await StepUpAsync(user, null);
        var smsAfter = CountTo(user.Phone);
        var code = api.LastCode(user.Phone);
        await MissAsync(user, 1);

        // When
        var right = await StepUpAsync(user, code);

        // Then: o código novo saiu, mas os erros continuam somados (4 + 1).
        Assert.Equal(HttpStatusCode.Accepted, ask.StatusCode);
        Assert.Equal(smsBefore + 1, smsAfter);
        Assert.Equal(HttpStatusCode.BadRequest, right.StatusCode);
        Assert.False(await StrongAuthAsync(user));
    }

    [Fact]
    public async Task Given_five_wrong_step_up_codes_When_asking_new_code_Then_202_without_sms_and_right_code_still_400()
    {
        // Given (o caso do achado: errar 5, pedir outro e ganhar mais 5)
        var user = await UserFactory.Responsavel(api);
        await StepUpAsync(user, null);
        var code = api.LastCode(user.Phone);
        await MissAsync(user, 5);
        var smsBefore = CountTo(user.Phone);

        // When
        var ask = await StepUpAsync(user, null);
        var right = await StepUpAsync(user, code);

        // Then: a resposta não muda, nenhum SMS sai e o código certo continua recusado.
        Assert.Equal(HttpStatusCode.Accepted, ask.StatusCode);
        Assert.Equal(smsBefore, CountTo(user.Phone));
        Assert.Equal(HttpStatusCode.BadRequest, right.StatusCode);
        Assert.False(await StrongAuthAsync(user));
    }

    [Fact]
    public async Task Given_step_up_locked_When_ten_minutes_pass_and_new_code_is_asked_Then_attempts_start_over()
    {
        // Given: travado depois de 5 erros, e a janela de 10 minutos vence.
        var user = await UserFactory.Responsavel(api);
        await StepUpAsync(user, null);
        await MissAsync(user, 5);
        api.Clock.Advance(TimeSpan.FromMinutes(10) + TimeSpan.FromSeconds(1));
        var smsBefore = CountTo(user.Phone);
        var ask = await StepUpAsync(user, null);
        var code = api.LastCode(user.Phone);
        await MissAsync(user, 4);

        // When
        var right = await StepUpAsync(user, code);

        // Then: o pedido novo começou do zero (mais 4 erros ainda deixam o certo passar).
        Assert.Equal(HttpStatusCode.Accepted, ask.StatusCode);
        Assert.Equal(smsBefore + 1, CountTo(user.Phone));
        Assert.Equal(HttpStatusCode.NoContent, right.StatusCode);
        Assert.True(await StrongAuthAsync(user));
    }

    private int CountTo(string contact) => api.Notifications.Sent.Count(m => m.To == contact);

    /// <summary>Erra o código do dia <paramref name="times"/> vezes (cada erro responde 400).</summary>
    private async Task MissAsync(TestUser user, int times)
    {
        var wrong = api.LastCode(user.Phone) == "000000" ? "111111" : "000000";
        for (var i = 0; i < times; i++)
        {
            Assert.Equal(HttpStatusCode.BadRequest, (await StepUpAsync(user, wrong)).StatusCode);
        }
    }

    private static string NewIp() =>
        $"10.{Random.Shared.Next(0, 255)}.{Random.Shared.Next(0, 255)}.{Random.Shared.Next(1, 255)}";

    /// <summary>POST /auth/step-up com a sessão da pessoa, de um IP novo a cada pedido.</summary>
    private static async Task<HttpResponseMessage> StepUpAsync(TestUser user, string? codigo)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, "/api/v1/auth/step-up")
        {
            Content = codigo is null ? JsonContent.Create(new { }) : JsonContent.Create(new { codigo }),
        };
        request.Headers.Add(SanduleakApiFactory.TestIpHeader, NewIp());
        return await user.Client.SendAsync(request);
    }

    private async Task<bool> StrongAuthAsync(TestUser user)
    {
        await using var conn = new NpgsqlConnection(api.Database.AdminConnection);
        await conn.OpenAsync();
        await using var cmd = new NpgsqlCommand(
            "select exists (select 1 from identity.sessions where user_id = @u and strong_auth_at is not null)", conn);
        cmd.Parameters.AddWithValue("u", user.Id.Value);
        return (bool)(await cmd.ExecuteScalarAsync())!;
    }
}
