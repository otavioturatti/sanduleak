using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Linha do tempo (desenho, seção 8): a entrada nasce quando o documento fica conferido e nunca muda (só inserção).
    /// Responsável e profissional com nível tudo veem todas; essencial, escola, visitante e revogado só as próprias.
    /// Nenhum valor de exame mora aqui.
    /// </summary>
    public partial class LinhaDoTempo : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table timeline.entries (
                    id          uuid        primary key,
                    child_id    uuid        not null references children.children (id) on delete restrict,
                    kind        text        not null check (kind in ('exame', 'documento')),
                    document_id uuid        not null unique references documents.documents (id) on delete restrict,
                    author_id   uuid        not null references identity.users (id) on delete restrict,
                    created_at  timestamptz not null
                );
                create index ix_entries_child on timeline.entries (child_id, created_at desc, id desc);

                alter table timeline.entries enable row level security;
                alter table timeline.entries force row level security;
                create policy entries_read on timeline.entries for select to sanduleak_app using (
                    access.level_of(child_id) = 'guardian'
                    or (access.level_of(child_id) = 'tudo' and not access.is_school()
                        and not exists (select 1 from access.grants g
                                        where g.child_id = timeline.entries.child_id
                                          and g.grantee_id = access.current_user_id()
                                          and g.kind = 'visita' and g.revoked_at is null))
                    or author_id = access.current_user_id());
                create policy entries_insert on timeline.entries for insert to sanduleak_app with check (
                    exists (select 1 from documents.documents d
                            where d.id = timeline.entries.document_id and d.child_id = timeline.entries.child_id
                              and d.uploaded_by = timeline.entries.author_id and d.status = 'conferido'));

                grant select, insert on timeline.entries to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table timeline.entries;");
        }
    }
}
