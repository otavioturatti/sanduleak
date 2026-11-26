// Tipos de exemplo só para provar que a regra de módulos acusa uma violação.
namespace Sanduleak.UnitTests.ArchFixture.Modules.Beta
{
    public sealed class BetaInterno { }
}

namespace Sanduleak.UnitTests.ArchFixture.Modules.Beta.Contracts
{
    public sealed class BetaContrato { }
}

namespace Sanduleak.UnitTests.ArchFixture.Modules.Alfa
{
    public sealed class AlfaUsaContrato
    {
        public Beta.Contracts.BetaContrato? Contrato { get; set; }
    }

    public sealed class AlfaUsaInterior
    {
        public Beta.BetaInterno? Interior { get; set; }
    }
}
