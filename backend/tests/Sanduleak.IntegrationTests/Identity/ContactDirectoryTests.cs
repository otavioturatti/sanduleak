using Sanduleak.Core.Modules.Identity;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Identity;

[Collection(ApiCompartilhada.Name)]
public sealed class ContactDirectoryTests(SanduleakApiFactory api)
{
    [Fact]
    public async Task Given_user_When_finding_contact_by_channel_Then_email_or_phone_as_registered()
    {
        // Given
        var user = await UserFactory.Responsavel(api);
        var directory = new ContactDirectory(api.Database.CreateWorkerContext);

        // When
        var email = await directory.FindAsync(user.Id, Channel.Email, CancellationToken.None);
        var phone = await directory.FindAsync(user.Id, Channel.Sms, CancellationToken.None);

        // Then
        Assert.Equal(user.Email, email);
        Assert.Equal(user.Phone, phone);
    }

    [Fact]
    public async Task Given_unknown_user_When_finding_contact_Then_null()
    {
        var directory = new ContactDirectory(api.Database.CreateWorkerContext);

        Assert.Null(await directory.FindAsync(UserId.New(), Channel.Email, CancellationToken.None));
    }
}
