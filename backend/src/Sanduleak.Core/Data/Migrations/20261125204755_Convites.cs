using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Convites (D07, v3: preso ao contato informado pela família). O banco guarda o índice HMAC do contato, nunca o
    /// contato. A aceitação é anônima: a RLS só mostra a linha cujo token o pedido trouxe (app.invite_token), e a
    /// concessão nasce do convite aceito pela própria pessoa, com quem convidou como autor.
    /// </summary>
    public partial class Convites : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create function access.invite_token() returns bytea
                language sql stable set search_path = pg_catalog as $$
                  select decode(nullif(current_setting('app.invite_token', true), ''), 'hex')
                $$;
                revoke execute on function access.invite_token() from public;
                grant execute on function access.invite_token() to sanduleak_app;

                create table access.invites (
                    id                  uuid        primary key,
                    child_id            uuid        not null references children.children (id) on delete restrict,
                    token_hash          bytea       not null unique check (length(token_hash) = 32),
                    level               text        not null check (level in ('tudo', 'essencial')),
                    user_kind           text        not null check (user_kind in ('profissional', 'escola', 'instrutor')),
                    contact_channel     text        not null check (contact_channel in ('email', 'celular')),
                    bound_contact_index bytea       not null check (length(bound_contact_index) = 32),
                    created_by          uuid        not null references identity.users (id),
                    created_at          timestamptz not null,
                    expires_at          timestamptz not null,
                    code_hash           bytea       check (length(code_hash) = 32),
                    code_expires_at     timestamptz,
                    code_attempts       int         not null default 0 check (code_attempts between 0 and 5),
                    accepted_by         uuid        references identity.users (id),
                    accepted_at         timestamptz
                );
                create index ix_invites_child on access.invites (child_id);

                alter table access.invites enable row level security;
                alter table access.invites force row level security;
                create policy invites_family on access.invites for select to sanduleak_app
                    using (access.level_of(child_id) = 'guardian');
                create policy invites_insert on access.invites for insert to sanduleak_app
                    with check (created_by = access.current_user_id() and access.level_of(child_id) = 'guardian');
                create policy invites_by_token on access.invites for select to sanduleak_app
                    using (token_hash = access.invite_token());
                create policy invites_accept on access.invites for update to sanduleak_app
                    using (token_hash = access.invite_token() and accepted_at is null)
                    with check (token_hash = access.invite_token());

                grant select, insert on access.invites to sanduleak_app;
                grant update (code_hash, code_expires_at, code_attempts, accepted_by, accepted_at) on access.invites to sanduleak_app;

                create policy grants_insert_by_invite on access.grants for insert to sanduleak_app with check (
                    grantee_id = access.current_user_id() and kind = 'convite' and revoked_at is null
                    and exists (select 1 from access.invites i
                                where i.token_hash = access.invite_token() and i.accepted_by = access.current_user_id()
                                  and i.child_id = grants.child_id and i.level = grants.level
                                  and i.created_by = grants.granted_by));
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy grants_insert_by_invite on access.grants;
                drop table access.invites;
                drop function access.invite_token();
                """);
        }
    }
}
