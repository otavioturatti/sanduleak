using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// A decisão "corrigido" passa a exigir a unidade em que a pessoa digitou o valor (conferida contra a unidade
    /// padrão do exame na API, nunca convertida automaticamente). Guardada para a leitura ficar completa.
    /// </summary>
    public partial class UnidadeNaCorrecao : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                alter table exams.decisions add column corrected_unit text;
                alter table exams.decisions add constraint decisions_corrected_unit_check
                    check ((decision = 'corrigido') = (corrected_unit is not null));
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                alter table exams.decisions drop constraint decisions_corrected_unit_check;
                alter table exams.decisions drop column corrected_unit;
                """);
        }
    }
}
