using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>Troca de canal perdido (D66): o registro trava downloads e espaço reservado por 24 horas.</summary>
    public partial class TrocaDeCanal : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table identity.channel_changes (
                    id                     uuid        primary key,
                    user_id                uuid        not null references identity.users (id) on delete restrict,
                    channel                text        not null check (channel in ('email', 'celular')),
                    changed_at             timestamptz not null,
                    downloads_locked_until timestamptz not null
                );
                create index ix_channel_changes_user on identity.channel_changes (user_id, downloads_locked_until);
                grant select, insert on identity.channel_changes to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table identity.channel_changes;");
        }
    }
}
