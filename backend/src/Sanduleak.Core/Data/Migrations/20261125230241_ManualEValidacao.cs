using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Documento sem leitura automática (D42): quem enviou registra à mão a data e o tipo, e nasce a entrada "manual" na
    /// linha do tempo, sem dado clínico. Validação de documento da família (D17): o profissional com nível tudo valida,
    /// e ganha o direito de decidir e confirmar as leituras daquele documento. Só inserção nas duas.
    /// </summary>
    public partial class ManualEValidacao : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                alter table timeline.entries drop constraint entries_kind_check;
                alter table timeline.entries add constraint entries_kind_check check (kind in ('exame', 'documento', 'manual'));
                alter table timeline.entries add column informed_date date;
                alter table timeline.entries add column informed_type text check (length(informed_type) between 1 and 100);
                alter table timeline.entries add constraint entries_manual_fields check (
                    (kind = 'manual') = (informed_date is not null and informed_type is not null));

                drop policy entries_insert on timeline.entries;
                create policy entries_insert on timeline.entries for insert to sanduleak_app with check (
                    exists (select 1 from documents.documents d
                            where d.id = timeline.entries.document_id and d.child_id = timeline.entries.child_id
                              and d.uploaded_by = timeline.entries.author_id
                              and ((timeline.entries.kind <> 'manual' and d.status = 'conferido')
                                   or (timeline.entries.kind = 'manual' and d.status = 'sem_leitura_automatica'
                                       and timeline.entries.author_id = access.current_user_id()))));

                create table documents.validations (
                    document_id  uuid        not null references documents.documents (id) on delete restrict,
                    validated_by uuid        not null references identity.users (id) on delete restrict,
                    validated_at timestamptz not null,
                    primary key (document_id, validated_by)
                );
                alter table documents.validations enable row level security;
                alter table documents.validations force row level security;
                create policy validations_read on documents.validations for select to sanduleak_app using (
                    exists (select 1 from documents.documents d where d.id = document_id));
                create policy validations_insert on documents.validations for insert to sanduleak_app with check (
                    validated_by = access.current_user_id() and not access.is_school()
                    and exists (select 1 from documents.documents d
                                where d.id = document_id and d.source = 'familia' and access.level_of(d.child_id) = 'tudo'));
                grant select, insert on documents.validations to sanduleak_app;

                -- Barreira 2 acompanha a regra nova: decide e confirma quem enviou ou quem validou o documento da família.
                drop policy results_insert on exams.results;
                create policy results_insert on exams.results for insert to sanduleak_app with check (
                    confirmed_by = access.current_user_id()
                    and exists (select 1 from documents.documents d join exams.readings r on r.document_id = d.id
                                where d.id = results.document_id and r.id = results.reading_id and d.child_id = results.child_id
                                  and (d.uploaded_by = access.current_user_id()
                                       or exists (select 1 from documents.validations v
                                                  where v.document_id = d.id and v.validated_by = access.current_user_id()))));
                drop policy decisions_write on exams.decisions;
                create policy decisions_write on exams.decisions for insert to sanduleak_app with check (
                    decided_by = access.current_user_id()
                    and exists (select 1 from exams.readings r join documents.documents d on d.id = r.document_id
                                where r.id = decisions.reading_id
                                  and (d.uploaded_by = access.current_user_id()
                                       or exists (select 1 from documents.validations v
                                                  where v.document_id = d.id and v.validated_by = access.current_user_id()))));
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy results_insert on exams.results;
                create policy results_insert on exams.results for insert to sanduleak_app with check (
                    confirmed_by = access.current_user_id()
                    and exists (select 1 from documents.documents d join exams.readings r on r.document_id = d.id
                                where d.id = results.document_id and r.id = results.reading_id
                                  and d.child_id = results.child_id and d.uploaded_by = access.current_user_id()));
                drop policy decisions_write on exams.decisions;
                create policy decisions_write on exams.decisions for insert to sanduleak_app with check (
                    decided_by = access.current_user_id()
                    and exists (select 1 from exams.readings r join documents.documents d on d.id = r.document_id
                                where r.id = decisions.reading_id and d.uploaded_by = access.current_user_id()));
                drop table documents.validations;
                drop policy entries_insert on timeline.entries;
                create policy entries_insert on timeline.entries for insert to sanduleak_app with check (
                    exists (select 1 from documents.documents d
                            where d.id = timeline.entries.document_id and d.child_id = timeline.entries.child_id
                              and d.uploaded_by = timeline.entries.author_id and d.status = 'conferido'));
                alter table timeline.entries drop constraint entries_manual_fields;
                alter table timeline.entries drop column informed_type;
                alter table timeline.entries drop column informed_date;
                alter table timeline.entries drop constraint entries_kind_check;
                alter table timeline.entries add constraint entries_kind_check check (kind in ('exame', 'documento'));
                """);
        }
    }
}
