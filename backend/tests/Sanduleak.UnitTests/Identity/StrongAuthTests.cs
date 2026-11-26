using Sanduleak.Core.Modules.Identity.Contracts;

namespace Sanduleak.UnitTests.Identity;

public sealed class StrongAuthTests
{
    // O dia civil é o de Brasília (UTC-3 fixo, sem horário de verão).
    [Theory]
    [InlineData("2026-11-25T13:00:00Z", "2026-11-25T23:00:00Z", true)]
    [InlineData("2026-11-25T13:00:00Z", "2026-11-26T03:30:00Z", false)]
    [InlineData("2026-11-26T02:00:00Z", "2026-11-25T23:00:00Z", true)]
    public void Given_code_confirmed_at_When_checking_now_Then_valid_only_on_same_day_in_brasilia(string at, string now, bool expected)
    {
        Assert.Equal(expected, StrongAuth.IsToday(DateTimeOffset.Parse(at, System.Globalization.CultureInfo.InvariantCulture),
            DateTimeOffset.Parse(now, System.Globalization.CultureInfo.InvariantCulture)));
    }

    [Fact]
    public void Given_never_confirmed_When_checking_Then_false()
    {
        Assert.False(StrongAuth.IsToday(null, DateTimeOffset.UtcNow));
    }
}
