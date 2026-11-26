using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Valores confirmados, só de inserção (D29): correção é linha nova com supersedes_id. RLS da v3 (seção 9):
    /// exames exigem responsável ou "tudo" e nunca escola (D24, D79); quem enviou vê o que enviou (D69).
    /// </summary>
    public partial class Resultados : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table exams.results (
                    id            uuid        primary key,
                    child_id      uuid        not null references children.children (id) on delete restrict,
                    exam_code     text        not null,
                    value         numeric     not null,
                    unit          text,
                    ref_text      text,
                    collected_at  date        not null,
                    lab_name      text,
                    document_id   uuid        not null references documents.documents (id) on delete restrict,
                    reading_id    uuid        not null references exams.readings (id) on delete restrict,
                    confirmed_by  uuid        not null references identity.users (id),
                    confirmed_at  timestamptz not null,
                    versions      jsonb       not null default '{}',
                    supersedes_id uuid        references exams.results (id)
                );
                create index ix_results_curve on exams.results (child_id, exam_code, collected_at);
                create index ix_results_document on exams.results (document_id);
                create unique index ux_results_reading on exams.results (reading_id) where supersedes_id is null;

                alter table exams.results enable row level security;
                alter table exams.results force row level security;
                create policy results_read on exams.results for select to sanduleak_app using (
                    (access.level_of(child_id) in ('guardian', 'tudo') and not access.is_school())
                    or exists (select 1 from documents.documents d
                               where d.id = document_id and d.uploaded_by = access.current_user_id()));
                create policy results_insert on exams.results for insert to sanduleak_app with check (
                    confirmed_by = access.current_user_id() and access.level_of(child_id) is not null);

                grant select, insert on exams.results to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table exams.results;");
        }
    }
}
