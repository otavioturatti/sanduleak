using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Link de visita (D09, D66): 24 horas, leitura e envio, preso ao primeiro aparelho, a família vê e cancela. Abrir
    /// é anônimo: a RLS mostra só a linha cujo token o pedido trouxe (app.visit_token). A concessão de visita nasce do
    /// link aberto pela própria pessoa, com quem gerou o link como autor e o mesmo prazo do link.
    /// access.guardians_of devolve só os ids dos responsáveis aprovados, para os avisos à família.
    /// </summary>
    public partial class LinkDeVisita : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create function access.visit_token() returns bytea
                language sql stable set search_path = pg_catalog as $$
                  select decode(nullif(current_setting('app.visit_token', true), ''), 'hex')
                $$;
                revoke execute on function access.visit_token() from public;
                grant execute on function access.visit_token() to sanduleak_app;

                create function access.guardians_of(p_child uuid) returns setof uuid
                language sql stable security definer set search_path = pg_catalog as $$
                  select g.user_id from children.guardians g
                  where g.child_id = p_child and g.proof_result = 'aprovado' and g.removed_at is null
                $$;
                alter function access.guardians_of(uuid) owner to sanduleak_policy;
                revoke execute on function access.guardians_of(uuid) from public;
                grant execute on function access.guardians_of(uuid) to sanduleak_app;

                create table access.visit_links (
                    id              uuid        primary key,
                    child_id        uuid        not null references children.children (id) on delete restrict,
                    token_hash      bytea       not null unique check (length(token_hash) = 32),
                    created_by      uuid        not null references identity.users (id),
                    created_at      timestamptz not null,
                    expires_at      timestamptz not null,
                    bound_device_id text        check (bound_device_id ~ '^[A-Za-z0-9_-]{1,64}$'),
                    visitor_id      uuid        references identity.users (id),
                    grant_id        uuid        references access.grants (id),
                    opened_at       timestamptz,
                    cancelled_at    timestamptz
                );
                create index ix_visit_links_child on access.visit_links (child_id) where cancelled_at is null;

                alter table access.visit_links enable row level security;
                alter table access.visit_links force row level security;
                create policy visit_links_family on access.visit_links for select to sanduleak_app
                    using (access.level_of(child_id) = 'guardian');
                create policy visit_links_insert on access.visit_links for insert to sanduleak_app
                    with check (created_by = access.current_user_id() and access.level_of(child_id) = 'guardian');
                create policy visit_links_cancel on access.visit_links for update to sanduleak_app
                    using (access.level_of(child_id) = 'guardian');
                create policy visit_links_by_token on access.visit_links for select to sanduleak_app
                    using (token_hash = access.visit_token());
                create policy visit_links_open on access.visit_links for update to sanduleak_app
                    using (token_hash = access.visit_token() and opened_at is null and cancelled_at is null)
                    with check (token_hash = access.visit_token());

                grant select, insert on access.visit_links to sanduleak_app;
                grant update (bound_device_id, visitor_id, grant_id, opened_at, cancelled_at) on access.visit_links to sanduleak_app;

                create policy grants_insert_by_visit on access.grants for insert to sanduleak_app with check (
                    grantee_id = access.current_user_id() and kind = 'visita' and level = 'tudo' and revoked_at is null
                    and exists (select 1 from access.visit_links v
                                where v.token_hash = access.visit_token() and v.cancelled_at is null
                                  and v.child_id = grants.child_id and v.created_by = grants.granted_by
                                  and v.expires_at = grants.expires_at));
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy grants_insert_by_visit on access.grants;
                drop table access.visit_links;
                drop function access.guardians_of(uuid);
                drop function access.visit_token();
                """);
        }
    }
}
