using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>Um esquema por módulo (v3, seção 6), todos do papel dono; cada papel só usa o que precisa.</summary>
    public partial class Esquemas : Migration
    {
        private static readonly string[] Schemas =
            ["identity", "children", "access", "documents", "exams", "timeline", "alerts", "school", "review", "notify", "audit", "queue"];

        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            foreach (var schema in Schemas)
            {
                migrationBuilder.Sql($"create schema {schema} authorization sanduleak_owner;");
                migrationBuilder.Sql($"revoke all on schema {schema} from public;");
            }

            migrationBuilder.Sql("""
                grant usage on schema identity, children, access, documents, exams, timeline, alerts, school, notify, audit, queue, review
                    to sanduleak_app;
                grant usage on schema identity, children, documents, exams, notify, audit, queue to sanduleak_worker;
                grant usage on schema review, identity to sanduleak_review;
                grant usage on schema audit to sanduleak_audit_reader;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            foreach (var schema in Schemas.Reverse())
            {
                migrationBuilder.Sql($"drop schema {schema} cascade;");
            }
        }
    }
}
