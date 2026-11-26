using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Liberação do documento completo (D23): colegas veem resumo e dados estruturados, nunca o documento completo sem a
    /// família liberar. Só inserção e "desfeito em"; liberar de novo é linha nova. Vê a liberação quem a recebeu e a família.
    /// </summary>
    public partial class LiberacaoDeDocumento : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table access.document_releases (
                    id          uuid        primary key,
                    document_id uuid        not null references documents.documents (id) on delete restrict,
                    child_id    uuid        not null references children.children (id) on delete restrict,
                    grantee_id  uuid        not null references identity.users (id) on delete restrict,
                    released_by uuid        not null references identity.users (id),
                    released_at timestamptz not null,
                    undone_by   uuid        references identity.users (id),
                    undone_at   timestamptz
                );
                create unique index ux_document_releases_active on access.document_releases (document_id, grantee_id)
                    where undone_at is null;

                alter table access.document_releases enable row level security;
                alter table access.document_releases force row level security;
                create policy releases_read on access.document_releases for select to sanduleak_app
                    using (grantee_id = access.current_user_id() or access.level_of(child_id) = 'guardian');
                create policy releases_insert on access.document_releases for insert to sanduleak_app
                    with check (released_by = access.current_user_id() and access.level_of(child_id) = 'guardian'
                                and exists (select 1 from documents.documents d
                                            where d.id = document_releases.document_id and d.child_id = document_releases.child_id));
                create policy releases_undo on access.document_releases for update to sanduleak_app
                    using (access.level_of(child_id) = 'guardian');

                grant select, insert on access.document_releases to sanduleak_app;
                grant update (undone_by, undone_at) on access.document_releases to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table access.document_releases;");
        }
    }
}
