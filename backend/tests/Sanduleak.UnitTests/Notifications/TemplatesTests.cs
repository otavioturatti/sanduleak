using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Modules.Notifications;

namespace Sanduleak.UnitTests.Notifications;

public sealed class TemplatesTests
{
    [Fact]
    public void Given_login_link_When_rendering_Then_fixed_text_with_link()
    {
        var text = Templates.Render(NotificationTemplate.LinkDeEntrada,
            new Dictionary<string, string> { ["link"] = "https://app.sanduleak.local/entrar?t=abc" });

        Assert.Equal("Para entrar no Sanduleak, abra este link em até 15 minutos: https://app.sanduleak.local/entrar?t=abc", text);
    }

    [Fact]
    public void Given_parameter_outside_allowed_When_rendering_Then_throws()
    {
        var extra = new Dictionary<string, string> { ["link"] = "https://x", ["nome"] = "Criança Fictícia" };

        Assert.Throws<ArgumentException>(() => Templates.Render(NotificationTemplate.LinkDeEntrada, extra));
    }

    [Fact]
    public void Given_parameter_value_with_line_break_When_rendering_Then_throws()
    {
        var injected = new Dictionary<string, string> { ["link"] = "https://x\nHemoglobina 9,1" };

        Assert.Throws<ArgumentException>(() => Templates.Render(NotificationTemplate.LinkDeEntrada, injected));
    }

    public static TheoryData<NotificationTemplate> All => [.. Enum.GetValues<NotificationTemplate>()];

    [Theory]
    [MemberData(nameof(All))]
    public void Given_every_template_When_inspecting_text_Then_only_placeholders_are_the_allowed_ones(NotificationTemplate template)
    {
        var placeholders = System.Text.RegularExpressions.Regex.Matches(Templates.RawText(template), @"\{(\w+)\}")
            .Select(m => m.Groups[1].Value)
            .ToHashSet();

        Assert.Equal(Templates.AllowedParameters(template).ToHashSet(), placeholders);
    }
}
