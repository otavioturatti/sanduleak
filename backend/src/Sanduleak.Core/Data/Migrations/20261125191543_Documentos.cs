using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Documentos enviados ao motor (desenho, seção 12). O arquivo fica no módulo de ingestão; aqui só o protocolo,
    /// o estado e as versões. RLS: responsável e nível "tudo" (nunca escola) leem; quem enviou sempre lê o seu.
    /// </summary>
    public partial class Documentos : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table documents.documents (
                    id                 uuid        primary key,
                    child_id           uuid        not null references children.children (id) on delete restrict,
                    uploaded_by        uuid        not null references identity.users (id) on delete restrict,
                    source             text        not null check (source in ('familia', 'profissional')),
                    status             text        not null check (status in ('recebido', 'limpando', 'aguardando_leitura', 'lendo',
                                           'aguardando_conferencia', 'sem_leitura_automatica', 'conferido', 'nao_confirmado',
                                           'recusado', 'indisponivel_no_motor')),
                    ingestion_protocol text        not null unique check (ingestion_protocol ~ '^[0-9a-f-]{36}$'),
                    module_state       text        not null,
                    recusa             text,
                    pages              int         check (pages between 1 and 100),
                    versions           jsonb       not null default '{}',
                    next_poll_at       timestamptz,
                    poll_interval_s    int         not null default 2 check (poll_interval_s between 1 and 60),
                    created_at         timestamptz not null,
                    updated_at         timestamptz not null
                );
                create index ix_documents_child_created on documents.documents (child_id, created_at);
                create index ix_documents_uploader on documents.documents (uploaded_by);
                create index ix_documents_poll on documents.documents (next_poll_at)
                    where status in ('recebido', 'limpando', 'aguardando_leitura', 'lendo');

                alter table documents.documents enable row level security;
                alter table documents.documents force row level security;
                create policy documents_read on documents.documents for select to sanduleak_app using (
                    (access.level_of(child_id) in ('guardian', 'tudo') and not access.is_school())
                    or uploaded_by = access.current_user_id());
                create policy documents_insert on documents.documents for insert to sanduleak_app with check (
                    uploaded_by = access.current_user_id() and access.level_of(child_id) is not null and not access.is_school());
                create policy documents_update on documents.documents for update to sanduleak_app using (
                    uploaded_by = access.current_user_id() or access.level_of(child_id) = 'guardian');
                create policy documents_worker on documents.documents for all to sanduleak_worker using (true) with check (true);

                grant select, insert on documents.documents to sanduleak_app;
                grant update (status, updated_at) on documents.documents to sanduleak_app;
                grant select, update on documents.documents to sanduleak_worker;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table documents.documents;");
        }
    }
}
