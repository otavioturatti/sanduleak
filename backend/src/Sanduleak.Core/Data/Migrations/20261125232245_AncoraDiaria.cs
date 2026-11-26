using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Conferência diária da cadeia (D39): uma âncora por dia com a cabeça da cadeia de operação e o carimbo de tempo dela.
    /// Só inserção. O Worker grava; o leitor do registro lê. O Worker também lê as cabeças para saber quais cadeias existem.
    /// </summary>
    public partial class AncoraDiaria : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table audit.anchors (
                    day             date        primary key,
                    last_seq        bigint      not null check (last_seq >= 0),
                    last_hash       bytea       not null check (length(last_hash) = 32),
                    timestamp_token bytea       not null check (length(timestamp_token) between 1 and 8192),
                    created_at      timestamptz not null
                );
                grant select, insert on audit.anchors to sanduleak_worker;
                grant select on audit.anchors to sanduleak_audit_reader;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table audit.anchors;");
        }
    }
}
