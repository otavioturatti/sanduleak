using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Páginas, cabeçalho e leituras que o Worker copia do motor (contrato 8.3). Leitura nunca é editada.
    /// RLS: só quem vê o documento vê as páginas, o cabeçalho e as leituras dele (a subconsulta passa pela RLS de documents).
    /// </summary>
    public partial class PaginasELeituras : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table documents.pages (
                    document_id  uuid        not null references documents.documents (id) on delete restrict,
                    number       int         not null check (number between 1 and 100),
                    module_state text        not null check (module_state in ('aguardando', 'lendo', 'pronta', 'falhou')),
                    straightened boolean     not null default false,
                    confirmed_by uuid        references identity.users (id),
                    confirmed_at timestamptz,
                    primary key (document_id, number)
                );

                create table documents.headers (
                    document_id         uuid    primary key references documents.documents (id) on delete restrict,
                    lab_name            text,
                    printed_patient     text,
                    collected_at        date,
                    collected_situation text    check (collected_situation in ('aceitar', 'confirmar')),
                    collected_reasons   text[]  not null default '{}',
                    released_at         date
                );

                create table exams.readings (
                    id          uuid        primary key,
                    document_id uuid        not null references documents.documents (id) on delete restrict,
                    page        int         not null check (page between 1 and 100),
                    ordem       int         not null check (ordem >= 1),
                    printed     jsonb       not null,
                    exam_code   text,
                    value       numeric,
                    unit        text,
                    std_value   numeric,
                    std_unit    text,
                    situation   text        not null check (situation in ('aceitar', 'confirmar')),
                    reasons     text[]      not null default '{}',
                    adjustments text[]      not null default '{}',
                    versions    jsonb       not null default '{}',
                    created_at  timestamptz not null,
                    unique (document_id, page, ordem)
                );

                alter table documents.pages enable row level security;
                alter table documents.pages force row level security;
                create policy pages_read on documents.pages for select to sanduleak_app
                    using (exists (select 1 from documents.documents d where d.id = document_id));
                create policy pages_update on documents.pages for update to sanduleak_app
                    using (exists (select 1 from documents.documents d where d.id = document_id));
                create policy pages_worker on documents.pages for all to sanduleak_worker using (true) with check (true);

                alter table documents.headers enable row level security;
                alter table documents.headers force row level security;
                create policy headers_read on documents.headers for select to sanduleak_app
                    using (exists (select 1 from documents.documents d where d.id = document_id));
                create policy headers_worker on documents.headers for all to sanduleak_worker using (true) with check (true);

                alter table exams.readings enable row level security;
                alter table exams.readings force row level security;
                create policy readings_read on exams.readings for select to sanduleak_app
                    using (exists (select 1 from documents.documents d where d.id = document_id));
                create policy readings_worker on exams.readings for all to sanduleak_worker using (true) with check (true);

                grant select on documents.pages, documents.headers, exams.readings to sanduleak_app;
                grant update (confirmed_by, confirmed_at) on documents.pages to sanduleak_app;
                grant select, insert, update on documents.pages, documents.headers to sanduleak_worker;
                grant select, insert on exams.readings to sanduleak_worker;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table exams.readings, documents.headers, documents.pages;");
        }
    }
}
