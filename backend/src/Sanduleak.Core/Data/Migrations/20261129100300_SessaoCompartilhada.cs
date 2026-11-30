using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Dispositivo compartilhado: atributo escolhido no momento do login, não amarrado ao tipo de conta. Marcada,
    /// a sessão nasce com duração bem mais curta (SessionIssuer.DuracaoCompartilhada), em vez dos 30 dias de sempre.
    /// </summary>
    public partial class SessaoCompartilhada : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("alter table identity.sessions add column shared_device boolean not null default false;");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("alter table identity.sessions drop column shared_device;");
        }
    }
}
