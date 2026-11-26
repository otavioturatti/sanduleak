using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>Decisão por item lido (certo, corrigido, não é exame), antes da confirmação da página (v3, seção 11).</summary>
    public partial class Decisoes : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table exams.decisions (
                    reading_id      uuid        primary key references exams.readings (id) on delete restrict,
                    decision        text        not null check (decision in ('certo', 'corrigido', 'nao_e_exame')),
                    corrected_value numeric,
                    decided_by      uuid        not null references identity.users (id),
                    decided_at      timestamptz not null,
                    check ((decision = 'corrigido') = (corrected_value is not null))
                );

                alter table exams.decisions enable row level security;
                alter table exams.decisions force row level security;
                create policy decisions_read on exams.decisions for select to sanduleak_app
                    using (exists (select 1 from exams.readings r where r.id = reading_id));
                create policy decisions_write on exams.decisions for insert to sanduleak_app
                    with check (decided_by = access.current_user_id() and exists (select 1 from exams.readings r where r.id = reading_id));
                create policy decisions_change on exams.decisions for update to sanduleak_app
                    using (decided_by = access.current_user_id());

                grant select, insert, update on exams.decisions to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table exams.decisions;");
        }
    }
}
