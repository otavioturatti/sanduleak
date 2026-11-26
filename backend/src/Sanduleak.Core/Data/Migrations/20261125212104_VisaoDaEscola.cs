using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Observações da escola (D79): só inserção. O responsável vê todas, a escola vê as próprias, os outros nada.
    /// Só conta de escola ou instrutor com acesso ativo escreve.
    /// </summary>
    public partial class VisaoDaEscola : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table school.observations (
                    id         uuid        primary key,
                    child_id   uuid        not null references children.children (id) on delete restrict,
                    author_id  uuid        not null references identity.users (id) on delete restrict,
                    theme      text        not null check (length(theme) between 1 and 100),
                    body       text        not null check (length(body) between 1 and 1000),
                    created_at timestamptz not null
                );
                create index ix_observations_child on school.observations (child_id, created_at desc);

                alter table school.observations enable row level security;
                alter table school.observations force row level security;
                create policy observations_read on school.observations for select to sanduleak_app using (
                    access.level_of(child_id) = 'guardian'
                    or (author_id = access.current_user_id() and access.is_school() and access.level_of(child_id) is not null));
                create policy observations_insert on school.observations for insert to sanduleak_app with check (
                    author_id = access.current_user_id() and access.is_school() and access.level_of(child_id) is not null);

                grant select, insert on school.observations to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table school.observations;");
        }
    }
}
