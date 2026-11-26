using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests;

/// <summary>A API em memória (com o próprio PostgreSQL em contêiner) para os testes de rota.</summary>
[CollectionDefinition(Name)]
public sealed class ApiCompartilhada : ICollectionFixture<SanduleakApiFactory>
{
    public const string Name = "api";
}
