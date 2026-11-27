using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Npgsql;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Alerts;

/// <summary>
/// Segunda barreira dos destinatários (validação do back, R3-3): a linha em alerts.recipients só entra amarrada ao
/// alerta, com a criança e o autor dele. Sem isso, quem tem acesso a outra criança, ou não foi escolhido, se punha como
/// destinatário por SQL e passava a ler o alerta. O caminho da API (o autor escolhe) está em AlertasTests.
/// </summary>
[Collection(ApiCompartilhada.Name)]
public sealed class DestinatariosTests(SanduleakApiFactory api)
{
    private const string Texto = "Aviso fictício da família.";

    private const string InsertRecipient =
        "insert into alerts.recipients (alert_id, user_id, child_id, author_id) values (@a, @u, @c, @u)";

    private static async Task<Guid> FamilyAlertAsync(TestChild child, object destinatarios)
    {
        var post = await child.Guardian.Client.PostAsJsonAsync($"/api/v1/children/{child.Id}/alerts", new { texto = Texto, destinatarios });
        Assert.Equal(HttpStatusCode.Created, post.StatusCode);
        return (await post.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("alertId").GetGuid();
    }

    private async Task<long> VisibleAlertsAsync(TestUser user, Guid alert)
    {
        await using var app = await ComoApp.BeginAsync(api.Database, user.Id);
        return (long)(await app.ScalarAsync("select count(*) from alerts.alerts where id = @a", ("a", alert)))!;
    }

    [Fact]
    public async Task Given_access_only_to_child_A_When_inserting_self_as_recipient_of_alert_of_B_with_child_A_by_hand_Then_refused()
    {
        // Given: um profissional só na criança A; a família da criança B escreve um alerta para todos.
        var childA = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var childB = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var outsider = await UserFactory.Profissional(api);
        await new TestData(api.Database).GrantAsync(childA.Id, outsider.Id, "essencial");
        var alertB = await FamilyAlertAsync(childB, "todos");

        // When
        await using var app = await ComoApp.BeginAsync(api.Database, outsider.Id);
        var error = await Assert.ThrowsAsync<PostgresException>(() =>
            app.ExecAsync(InsertRecipient, ("a", alertB), ("u", outsider.Id.Value), ("c", childA.Id.Value)));

        // Then
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, error.SqlState);
        Assert.Equal(0, await VisibleAlertsAsync(outsider, alertB));
    }

    [Fact]
    public async Task Given_professional_not_chosen_When_inserting_self_as_recipient_of_family_alert_by_hand_Then_refused()
    {
        // Given: dois profissionais na criança; a família escreve só para o primeiro.
        var child = await ChildFactory.WithGuardian(api, await UserFactory.Responsavel(api));
        var data = new TestData(api.Database);
        var chosen = await UserFactory.Profissional(api);
        var other = await UserFactory.Profissional(api);
        await data.GrantAsync(child.Id, chosen.Id, "tudo");
        await data.GrantAsync(child.Id, other.Id, "tudo");
        var alert = await FamilyAlertAsync(child, new[] { chosen.Id.Value });

        // When (a linha com a criança certa, mas quem a põe não é o autor do alerta)
        await using var app = await ComoApp.BeginAsync(api.Database, other.Id);
        var error = await Assert.ThrowsAsync<PostgresException>(() =>
            app.ExecAsync(InsertRecipient, ("a", alert), ("u", other.Id.Value), ("c", child.Id.Value)));

        // Then
        Assert.Equal(PostgresErrorCodes.InsufficientPrivilege, error.SqlState);
        Assert.Equal(0, await VisibleAlertsAsync(other, alert));
    }
}
