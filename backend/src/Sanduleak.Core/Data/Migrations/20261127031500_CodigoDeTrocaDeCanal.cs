using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Código da troca de canal (achado R1-1): o contato novo só entra na conta com o código que chegou nele. Um código por
    /// sessão e canal, preso à sessão e ao contato novo pelo hash salgado com o segredo que o banco não guarda (o contato
    /// não fica aqui); no máximo 5 tentativas, que não zeram enquanto o código vale.
    /// </summary>
    public partial class CodigoDeTrocaDeCanal : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table identity.channel_codes (
                    session_hash bytea       not null references identity.sessions (id_hash) on delete cascade,
                    channel      text        not null check (channel in ('email', 'celular')),
                    code_hash    bytea       not null check (length(code_hash) = 32),
                    expires_at   timestamptz not null,
                    attempts     int         not null default 0 check (attempts between 0 and 5),
                    primary key (session_hash, channel)
                );

                grant select, insert, update, delete on identity.channel_codes to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table identity.channel_codes;");
        }
    }
}
