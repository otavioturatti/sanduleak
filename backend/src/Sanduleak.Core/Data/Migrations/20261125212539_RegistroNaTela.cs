using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Registro de acessos na tela: o papel da aplicação continua sem ler audit.events; lê só por access.audit_of, que
    /// corta por dentro (responsável aprovado vê tudo da criança; quem tem acesso ativo, só os eventos em que é o ator).
    /// access.first_accesses marca a primeira ação permitida de cada pessoa na criança, para o aviso PrimeiroAcesso
    /// sair uma vez só.
    /// </summary>
    public partial class RegistroNaTela : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                grant usage on schema audit to sanduleak_policy;
                grant select on audit.events to sanduleak_policy;

                create function access.audit_of(p_child uuid, p_before bigint, p_limit int)
                returns table (seq bigint, at timestamptz, actor uuid, actor_kind text, action text, result text)
                language sql stable security definer set search_path = pg_catalog as $$
                  select e.seq, e.at, e.actor, u.kind, e.action, e.result
                  from audit.events e left join identity.users u on u.id = e.actor
                  where e.chain_id = p_child
                    and (access.level_of(p_child) = 'guardian'
                         or (e.actor = access.current_user_id() and access.level_of(p_child) is not null))
                    and (p_before is null or e.seq < p_before)
                  order by e.seq desc
                  limit least(greatest(p_limit, 1), 101)
                $$;
                alter function access.audit_of(uuid, bigint, int) owner to sanduleak_policy;
                revoke execute on function access.audit_of(uuid, bigint, int) from public;
                grant execute on function access.audit_of(uuid, bigint, int) to sanduleak_app;

                create table access.first_accesses (
                    child_id uuid        not null references children.children (id) on delete restrict,
                    user_id  uuid        not null references identity.users (id) on delete restrict,
                    at       timestamptz not null,
                    primary key (child_id, user_id)
                );
                alter table access.first_accesses enable row level security;
                alter table access.first_accesses force row level security;
                create policy first_accesses_read on access.first_accesses for select to sanduleak_app using (
                    user_id = access.current_user_id() or access.level_of(child_id) = 'guardian');
                create policy first_accesses_insert on access.first_accesses for insert to sanduleak_app with check (
                    user_id = access.current_user_id() and access.level_of(child_id) is not null);
                grant select, insert on access.first_accesses to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop table access.first_accesses;
                drop function access.audit_of(uuid, bigint, int);
                revoke select on audit.events from sanduleak_policy;
                revoke usage on schema audit from sanduleak_policy;
                """);
        }
    }
}
