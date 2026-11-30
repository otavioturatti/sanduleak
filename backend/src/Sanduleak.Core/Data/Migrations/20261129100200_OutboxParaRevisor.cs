using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// O revisor avisa o interessado que a solicitação foi decidida (vínculo ou selo), pela mesma fila de avisos,
    /// na mesma transação da decisão. Nenhum dado clínico passa por aqui.
    /// </summary>
    public partial class OutboxParaRevisor : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                grant usage on schema notify to sanduleak_review;
                grant insert on notify.outbox to sanduleak_review;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                revoke insert on notify.outbox from sanduleak_review;
                revoke usage on schema notify from sanduleak_review;
                """);
        }
    }
}
