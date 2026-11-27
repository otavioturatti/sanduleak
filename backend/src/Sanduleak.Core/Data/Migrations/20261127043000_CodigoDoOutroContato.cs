using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Convite que cria conta (achado R1-1): o contato que não está preso ao convite recebe o próprio código, e a conta só
    /// nasce com ele confirmado. Só o hash, salgado com o token do convite e com o contato digitado (o contato não fica
    /// aqui); os erros somam nas mesmas 5 tentativas do convite.
    /// </summary>
    public partial class CodigoDoOutroContato : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                alter table access.invites
                    add column other_code_hash       bytea check (length(other_code_hash) = 32),
                    add column other_code_expires_at timestamptz;
                grant update (other_code_hash, other_code_expires_at) on access.invites to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("alter table access.invites drop column other_code_hash, drop column other_code_expires_at;");
        }
    }
}
