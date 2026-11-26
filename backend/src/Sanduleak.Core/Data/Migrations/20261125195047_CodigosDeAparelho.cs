using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Códigos de 6 dígitos (D40 e v3 seção 7): aparelho novo, preso ao link e ao aparelho; código do dia, preso à sessão.
    /// Só o hash salgado com o segredo que o banco não guarda; no máximo 5 tentativas.
    /// </summary>
    public partial class CodigosDeAparelho : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table identity.device_codes (
                    token_hash bytea       not null check (length(token_hash) = 32),
                    device_id  text        not null check (device_id ~ '^[A-Za-z0-9_-]{1,64}$'),
                    code_hash  bytea       not null check (length(code_hash) = 32),
                    expires_at timestamptz not null,
                    attempts   int         not null default 0 check (attempts between 0 and 5),
                    created_at timestamptz not null,
                    used_at    timestamptz,
                    primary key (token_hash, device_id)
                );

                create table identity.step_up_codes (
                    session_hash bytea       primary key references identity.sessions (id_hash) on delete cascade,
                    code_hash    bytea       not null check (length(code_hash) = 32),
                    expires_at   timestamptz not null,
                    attempts     int         not null default 0 check (attempts between 0 and 5)
                );

                grant select, insert, update on identity.device_codes to sanduleak_app;
                grant select, insert, update, delete on identity.step_up_codes to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table identity.step_up_codes, identity.device_codes;");
        }
    }
}
