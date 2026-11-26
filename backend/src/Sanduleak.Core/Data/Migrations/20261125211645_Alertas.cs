using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Alertas (v3, seção 8): só texto, de 1 a 1000 caracteres. A família e o visitante veem todos; os outros, os que
    /// escreveram ou receberam. Só o autor encerra; só o destinatário marca "ciente". A lista de destinatários repete
    /// criança e autor para a política dela não depender da tabela de alertas (sem recursão entre políticas).
    /// access.people_of devolve só os ids de quem tem acesso ativo, para "todos" e para validar destinatário.
    /// </summary>
    public partial class Alertas : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create function access.people_of(p_child uuid) returns setof uuid
                language sql stable security definer set search_path = pg_catalog as $$
                  select g.user_id from children.guardians g
                  where g.child_id = p_child and g.proof_result = 'aprovado' and g.removed_at is null
                  union
                  select a.grantee_id from access.grants a
                  where a.child_id = p_child and a.revoked_at is null and (a.expires_at is null or a.expires_at > now())
                $$;
                create function access.is_visitor(p_child uuid) returns boolean
                language sql stable security definer set search_path = pg_catalog as $$
                  select exists (select 1 from access.grants a
                                 where a.child_id = p_child and a.grantee_id = access.current_user_id() and a.kind = 'visita'
                                   and a.revoked_at is null and (a.expires_at is null or a.expires_at > now()))
                $$;
                alter function access.people_of(uuid) owner to sanduleak_policy;
                alter function access.is_visitor(uuid) owner to sanduleak_policy;
                revoke execute on function access.people_of(uuid), access.is_visitor(uuid) from public;
                grant execute on function access.people_of(uuid), access.is_visitor(uuid) to sanduleak_app;

                create table alerts.alerts (
                    id         uuid        primary key,
                    child_id   uuid        not null references children.children (id) on delete restrict,
                    author_id  uuid        not null references identity.users (id) on delete restrict,
                    origin     text        not null check (origin in ('familia', 'profissional', 'escola')),
                    body       text        not null check (length(body) between 1 and 1000),
                    created_at timestamptz not null,
                    closed_at  timestamptz
                );
                create index ix_alerts_child on alerts.alerts (child_id, created_at desc);

                create table alerts.recipients (
                    alert_id  uuid        not null references alerts.alerts (id) on delete restrict,
                    user_id   uuid        not null references identity.users (id) on delete restrict,
                    child_id  uuid        not null references children.children (id) on delete restrict,
                    author_id uuid        not null references identity.users (id) on delete restrict,
                    acked_at  timestamptz,
                    primary key (alert_id, user_id)
                );
                create index ix_recipients_user on alerts.recipients (user_id);

                alter table alerts.alerts enable row level security;
                alter table alerts.alerts force row level security;
                alter table alerts.recipients enable row level security;
                alter table alerts.recipients force row level security;

                create policy recipients_read on alerts.recipients for select to sanduleak_app using (
                    user_id = access.current_user_id() or author_id = access.current_user_id()
                    or access.level_of(child_id) = 'guardian' or access.is_visitor(child_id));
                create policy recipients_insert on alerts.recipients for insert to sanduleak_app with check (
                    author_id = access.current_user_id() and access.level_of(child_id) is not null);
                create policy recipients_ack on alerts.recipients for update to sanduleak_app
                    using (user_id = access.current_user_id()) with check (user_id = access.current_user_id());

                create policy alerts_read on alerts.alerts for select to sanduleak_app using (
                    author_id = access.current_user_id()
                    or access.level_of(child_id) = 'guardian' or access.is_visitor(child_id)
                    or exists (select 1 from alerts.recipients r
                               where r.alert_id = alerts.alerts.id and r.user_id = access.current_user_id()));
                create policy alerts_insert on alerts.alerts for insert to sanduleak_app with check (
                    author_id = access.current_user_id() and access.level_of(child_id) is not null);
                create policy alerts_close on alerts.alerts for update to sanduleak_app
                    using (author_id = access.current_user_id()) with check (author_id = access.current_user_id());

                grant select, insert on alerts.alerts, alerts.recipients to sanduleak_app;
                grant update (closed_at) on alerts.alerts to sanduleak_app;
                grant update (acked_at) on alerts.recipients to sanduleak_app;

                grant usage on schema alerts to sanduleak_policy;
                grant select (id, child_id) on alerts.alerts to sanduleak_policy;
                create or replace function access.owner_child(p_kind text, p_id uuid) returns uuid
                language sql stable security definer set search_path = pg_catalog as $$
                    select case p_kind
                        when 'documento' then (select d.child_id from documents.documents d where d.id = p_id)
                        when 'leitura' then (select d.child_id from exams.readings r
                                             join documents.documents d on d.id = r.document_id where r.id = p_id)
                        when 'alerta' then (select a.child_id from alerts.alerts a where a.id = p_id)
                    end
                $$;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create or replace function access.owner_child(p_kind text, p_id uuid) returns uuid
                language sql stable security definer set search_path = pg_catalog as $$
                    select case p_kind
                        when 'documento' then (select d.child_id from documents.documents d where d.id = p_id)
                        when 'leitura' then (select d.child_id from exams.readings r
                                             join documents.documents d on d.id = r.document_id where r.id = p_id)
                    end
                $$;
                drop table alerts.recipients, alerts.alerts;
                revoke usage on schema alerts from sanduleak_policy;
                drop function access.people_of(uuid), access.is_visitor(uuid);
                """);
        }
    }
}
