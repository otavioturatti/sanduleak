using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>Fila de avisos sem dado de saúde e sem segredo (v3, seção 15: notify.outbox).</summary>
    public partial class SaidaDeAvisos : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table notify.outbox (
                    id         uuid        primary key,
                    user_id    uuid        not null,
                    channel    text        not null check (channel in ('email', 'sms')),
                    template   text        not null check (template ~ '^[a-z_]{1,60}$'),
                    created_at timestamptz not null,
                    sent_at    timestamptz
                );
                create index ix_outbox_pending on notify.outbox (created_at) where sent_at is null;

                grant insert on notify.outbox to sanduleak_app;
                grant select, update (sent_at) on notify.outbox to sanduleak_worker;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table notify.outbox;");
        }
    }
}
