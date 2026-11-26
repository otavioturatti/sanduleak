using Sanduleak.Core.Data;

namespace Sanduleak.UnitTests;

public sealed class ArchitectureTests
{
    [Fact]
    public void Given_modules_When_inspecting_dependencies_Then_no_module_uses_internals_of_another()
    {
        // Given
        var core = typeof(AppDbContext).Assembly;

        // When
        var violations = ModuleRules.Violations(core);

        // Then
        Assert.Empty(violations);
    }
}

public sealed class ModuleRulesTests
{
    [Fact]
    public void Given_module_using_interior_of_another_When_checking_Then_violation_names_the_type()
    {
        // Given
        var assembly = typeof(ModuleRulesTests).Assembly;

        // When
        var violations = ModuleRules.Violations(assembly, "Sanduleak.UnitTests.ArchFixture.Modules");

        // Then
        var violation = Assert.Single(violations);
        Assert.Contains("AlfaUsaInterior", violation, StringComparison.Ordinal);
    }
}
