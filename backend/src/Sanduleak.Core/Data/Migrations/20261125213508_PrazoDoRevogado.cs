using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Prazo do revogado (D69): o Worker lê só as colunas das concessões que a tarefa diária precisa (quem, qual criança,
    /// revogada quando, vence quando). Nada de nível nem de quem concedeu.
    /// </summary>
    public partial class PrazoDoRevogado : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                grant usage on schema access to sanduleak_worker;
                grant select (child_id, grantee_id, revoked_at, expires_at) on access.grants to sanduleak_worker;
                create policy grants_worker on access.grants for select to sanduleak_worker using (true);
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy grants_worker on access.grants;
                revoke select (child_id, grantee_id, revoked_at, expires_at) on access.grants from sanduleak_worker;
                revoke usage on schema access from sanduleak_worker;
                """);
        }
    }
}
