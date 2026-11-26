using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Crianças, responsáveis e concessões, com a segunda barreira (v3, seção 9): RLS ligada e forçada, e as
    /// funções de política donas do papel sanduleak_policy (BYPASSRLS só para elas, sem recursão).
    /// </summary>
    public partial class AcessoECriancas : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table children.children (
                    id         uuid        primary key,
                    name       text        not null check (length(name) between 1 and 200),
                    birth_date date        not null,
                    created_by uuid        not null references identity.users (id) on delete restrict,
                    created_at timestamptz not null
                );
                create index ix_children_created_by on children.children (created_by);

                create table children.guardians (
                    child_id         uuid        not null references children.children (id) on delete restrict,
                    user_id          uuid        not null references identity.users (id) on delete restrict,
                    proof_result     text        not null default 'pendente' check (proof_result in ('pendente', 'aprovado', 'recusado')),
                    proof_checked_by uuid        references identity.users (id),
                    proof_checked_at timestamptz,
                    removed_at       timestamptz,
                    removed_basis    text,
                    created_at       timestamptz not null,
                    primary key (child_id, user_id)
                );
                create index ix_guardians_user on children.guardians (user_id);

                create table access.grants (
                    id         uuid        primary key,
                    child_id   uuid        not null references children.children (id) on delete restrict,
                    grantee_id uuid        not null references identity.users (id) on delete restrict,
                    level      text        not null check (level in ('tudo', 'essencial')),
                    kind       text        not null check (kind in ('convite', 'visita')),
                    granted_by uuid        not null references identity.users (id),
                    granted_at timestamptz not null,
                    expires_at timestamptz,
                    revoked_at timestamptz,
                    revoked_by uuid        references identity.users (id)
                );
                create index ix_grants_child on access.grants (child_id);
                create index ix_grants_grantee_child_active on access.grants (grantee_id, child_id) where revoked_at is null;

                -- Funções de política. current_user_id lê o que o interceptador passou na transação.
                create function access.current_user_id() returns uuid
                language sql stable set search_path = pg_catalog as $$
                  select nullif(current_setting('app.user_id', true), '')::uuid
                $$;

                create function access.level_of(p_child uuid) returns text
                language sql stable security definer set search_path = pg_catalog as $$
                  select case
                    when exists (select 1 from children.guardians g
                                 where g.child_id = p_child and g.removed_at is null and g.proof_result = 'aprovado'
                                   and g.user_id = access.current_user_id()) then 'guardian'
                    else (select a.level from access.grants a
                          where a.child_id = p_child and a.revoked_at is null
                            and (a.expires_at is null or a.expires_at > now())
                            and a.grantee_id = access.current_user_id()
                          order by a.granted_at desc limit 1)
                  end
                $$;

                create function access.is_school() returns boolean
                language sql stable security definer set search_path = pg_catalog as $$
                  select exists (select 1 from identity.users u
                                 where u.id = access.current_user_id() and u.kind in ('escola', 'instrutor'))
                $$;

                grant usage, create on schema access to sanduleak_policy;
                grant usage on schema children, identity to sanduleak_policy;
                grant select on children.guardians, access.grants, identity.users to sanduleak_policy;
                alter function access.level_of(uuid) owner to sanduleak_policy;
                alter function access.is_school() owner to sanduleak_policy;
                revoke execute on function access.current_user_id(), access.level_of(uuid), access.is_school() from public;
                grant execute on function access.current_user_id(), access.level_of(uuid), access.is_school()
                    to sanduleak_app, sanduleak_worker;
                grant execute on function access.current_user_id() to sanduleak_policy;

                alter table children.children enable row level security;
                alter table children.children force row level security;
                create policy children_read on children.children for select to sanduleak_app
                    using (access.level_of(id) is not null or created_by = access.current_user_id());
                create policy children_insert on children.children for insert to sanduleak_app
                    with check (created_by = access.current_user_id());

                alter table children.guardians enable row level security;
                alter table children.guardians force row level security;
                create policy guardians_read on children.guardians for select to sanduleak_app
                    using (user_id = access.current_user_id() or access.level_of(child_id) = 'guardian');
                create policy guardians_insert on children.guardians for insert to sanduleak_app
                    with check (user_id = access.current_user_id() and proof_result = 'pendente');

                alter table access.grants enable row level security;
                alter table access.grants force row level security;
                create policy grants_read on access.grants for select to sanduleak_app
                    using (grantee_id = access.current_user_id() or access.level_of(child_id) = 'guardian');

                grant select, insert on children.children, children.guardians to sanduleak_app;
                grant select on access.grants to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop table access.grants, children.guardians, children.children;
                drop function access.is_school(), access.level_of(uuid), access.current_user_id();
                """);
        }
    }
}
