using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests;

/// <summary>Um PostgreSQL em contêiner para toda a suíte de integração.</summary>
[CollectionDefinition(Name)]
public sealed class BancoCompartilhado : ICollectionFixture<DatabaseFixture>
{
    public const string Name = "banco";
}
