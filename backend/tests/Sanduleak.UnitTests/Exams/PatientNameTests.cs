using Sanduleak.Core.Modules.Exams.Leituras;

namespace Sanduleak.UnitTests.Exams;

public sealed class PatientNameTests
{
    [Theory]
    [InlineData("CRIANÇA  FICTÍCIA", "Criança Fictícia", true)]
    [InlineData(" crianca ficticia ", "Criança Fictícia", true)]
    [InlineData("Outra Pessoa Fictícia", "Criança Fictícia", false)]
    public void Given_printed_name_When_matching_child_Then_ignores_accents_case_and_spaces(string printed, string child, bool expected)
    {
        Assert.Equal(expected, PatientName.Matches(printed, child));
    }

    [Fact]
    public void Given_no_printed_name_When_matching_Then_null()
    {
        Assert.Null(PatientName.Matches(null, "Criança Fictícia"));
    }
}
