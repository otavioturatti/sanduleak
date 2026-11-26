using System.Reflection;
using NetArchTest.Rules;

namespace Sanduleak.UnitTests;

/// <summary>
/// Regra do monólito modular: um módulo só usa de outro o que está na pasta Contracts dele.
/// </summary>
public static class ModuleRules
{
    public const string CoreModules = "Sanduleak.Core.Modules";

    public static IReadOnlyList<string> Violations(Assembly assembly, string modulesRoot = CoreModules)
    {
        var prefix = modulesRoot + ".";
        var typesByModule = assembly.GetTypes()
            .Where(t => t.Namespace is not null && t.Namespace.StartsWith(prefix, StringComparison.Ordinal))
            .GroupBy(t => t.Namespace![prefix.Length..].Split('.')[0])
            .ToDictionary(g => g.Key, g => g.ToList());

        var violations = new List<string>();
        foreach (var (module, _) in typesByModule)
        {
            var forbidden = typesByModule
                .Where(other => other.Key != module)
                .SelectMany(other => other.Value
                    .Where(t => !t.Namespace!.StartsWith($"{prefix}{other.Key}.Contracts", StringComparison.Ordinal))
                    .Select(t => t.FullName!))
                .ToArray();
            if (forbidden.Length == 0)
            {
                continue;
            }

            var result = Types.InAssembly(assembly)
                .That().ResideInNamespace($"{prefix}{module}")
                .ShouldNot().HaveDependencyOnAny(forbidden)
                .GetResult();
            if (!result.IsSuccessful)
            {
                violations.AddRange(result.FailingTypeNames ?? []);
            }
        }

        return violations;
    }
}
