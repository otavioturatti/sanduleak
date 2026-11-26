using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Código pessoal do profissional, escola e instrutor (v3: "já cadastrado, tem um código ou QR pessoal para passar à
    /// família"; só o hash). Concessões: o responsável com vínculo aprovado concede, muda o nível e revoga (D08, D68).
    /// </summary>
    public partial class CodigoPessoalEConcessoes : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table identity.personal_codes (
                    user_id    uuid        primary key references identity.users (id) on delete restrict,
                    code_hash  bytea       not null unique check (length(code_hash) = 32),
                    created_at timestamptz not null
                );
                grant select, insert, update on identity.personal_codes to sanduleak_app;

                create policy grants_insert on access.grants for insert to sanduleak_app with check (
                    granted_by = access.current_user_id() and access.level_of(child_id) = 'guardian' and revoked_at is null);
                create policy grants_update on access.grants for update to sanduleak_app
                    using (access.level_of(child_id) = 'guardian');
                grant insert on access.grants to sanduleak_app;
                grant update (level, revoked_at, revoked_by) on access.grants to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                revoke insert, update on access.grants from sanduleak_app;
                drop policy grants_update on access.grants;
                drop policy grants_insert on access.grants;
                drop table identity.personal_codes;
                """);
        }
    }
}
