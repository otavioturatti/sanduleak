using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Segundo responsável (D04, D67, D70): um responsável aprovado pede, o pedido entra pendente e passa pela mesma
    /// conferência; nenhum remove o outro (não há política de update nem delete). Cartão "Sobre a criança" (D61):
    /// só inserção, cada edição é versão nova com supersedes_id; lê quem tem acesso, escreve o responsável.
    /// </summary>
    public partial class SegundoResponsavelESobre : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create policy guardians_insert_by_guardian on children.guardians for insert to sanduleak_app
                    with check (proof_result = 'pendente' and access.level_of(child_id) = 'guardian'
                                and user_id <> access.current_user_id());

                create table children.about_versions (
                    id            uuid        primary key,
                    child_id      uuid        not null references children.children (id) on delete restrict,
                    content       text        not null check (length(content) between 1 and 4000),
                    author_id     uuid        not null references identity.users (id),
                    created_at    timestamptz not null,
                    supersedes_id uuid        references children.about_versions (id)
                );
                create index ix_about_child on children.about_versions (child_id, created_at desc);
                create unique index ux_about_supersedes on children.about_versions (supersedes_id) where supersedes_id is not null;

                alter table children.about_versions enable row level security;
                alter table children.about_versions force row level security;
                create policy about_read on children.about_versions for select to sanduleak_app
                    using (access.level_of(child_id) is not null);
                create policy about_insert on children.about_versions for insert to sanduleak_app
                    with check (author_id = access.current_user_id() and access.level_of(child_id) = 'guardian');

                grant select, insert on children.about_versions to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop table children.about_versions;
                drop policy guardians_insert_by_guardian on children.guardians;
                """);
        }
    }
}
