using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Validação do back (commit 608967d): achados em que só o handler segurava e o banco aceitava.
    /// R2-3: id de criança que não existe resolve como nulo, por uma função estreita por cima da RLS (o mesmo molde de
    /// access.owner_child); GUID inventado na URL não abre cadeia no registro.
    /// R3-3: a linha de destinatário só entra com a criança e o autor do próprio alerta. A conferência passa por função
    /// estreita, porque a política de alerts.alerts já lê alerts.recipients (sem recursão entre políticas).
    /// R3-4: convite e link de visita geram uma concessão, uma vez só. O convite (grant_id novo) e o link (grant_id que já
    /// existia) gravam o id da concessão na mesma transação, antes dela nascer (chave estrangeira conferida no commit),
    /// e a política só aceita a concessão com esse id, de quem aceitou ou abriu, dentro do prazo pelo relógio do banco.
    /// Depois de aceito ou aberto, as políticas de update já não deixam trocar o id: revogada, não volta.
    /// R3-5: confirmar página, levar o documento a conferido e criar entrada de exame ou documento na linha do tempo só
    /// quem enviou ou quem validou o documento (a regra de exams.results); a página se confirma em nome de quem confirma. O responsável não tem caminho legítimo de update em documents.documents (liberação e validação gravam
    /// em access.document_releases e documents.validations; a API só leva a conferido), então basta a política por linha.
    /// </summary>
    public partial class BarreiraDoBancoNoAcesso : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                -- R2-3: a própria criança, se existe. Só o id sai, e só para quem já trouxe o id na URL.
                grant select (id) on children.children to sanduleak_policy;
                create function access.existing_child(p_id uuid) returns uuid
                language sql stable security definer set search_path = pg_catalog as $$
                    select c.id from children.children c where c.id = p_id
                $$;
                alter function access.existing_child(uuid) owner to sanduleak_policy;
                revoke execute on function access.existing_child(uuid) from public;
                grant execute on function access.existing_child(uuid) to sanduleak_app;

                -- R3-3: o alerta é desta criança e deste autor. Só responde sim ou não para o trio que o pedido trouxe.
                grant select (author_id) on alerts.alerts to sanduleak_policy;
                create function access.alert_matches(p_alert uuid, p_child uuid, p_author uuid) returns boolean
                language sql stable security definer set search_path = pg_catalog as $$
                    select exists (select 1 from alerts.alerts a
                                   where a.id = p_alert and a.child_id = p_child and a.author_id = p_author)
                $$;
                alter function access.alert_matches(uuid, uuid, uuid) owner to sanduleak_policy;
                revoke execute on function access.alert_matches(uuid, uuid, uuid) from public;
                grant execute on function access.alert_matches(uuid, uuid, uuid) to sanduleak_app;
                drop policy recipients_insert on alerts.recipients;
                create policy recipients_insert on alerts.recipients for insert to sanduleak_app with check (
                    author_id = access.current_user_id() and access.level_of(child_id) is not null
                    and access.alert_matches(alert_id, child_id, author_id));

                -- R3-4, convite: a concessão é a que o convite aceito gravou, de quem aceitou, com prazo, convite no prazo.
                alter table access.invites add column grant_id uuid references access.grants (id) deferrable initially deferred;
                grant update (grant_id) on access.invites to sanduleak_app;
                drop policy grants_insert_by_invite on access.grants;
                create policy grants_insert_by_invite on access.grants for insert to sanduleak_app with check (
                    grantee_id = access.current_user_id() and kind = 'convite' and revoked_at is null and expires_at is not null
                    and exists (select 1 from access.invites i
                                where i.token_hash = access.invite_token() and i.accepted_by = access.current_user_id()
                                  and i.accepted_at is not null and i.grant_id = grants.id and i.expires_at > now()
                                  and i.child_id = grants.child_id and i.level = grants.level
                                  and i.created_by = grants.granted_by));

                -- R3-4, link de visita: a concessão é a que o link aberto gravou, do visitante que abriu, link no prazo.
                alter table access.visit_links alter constraint visit_links_grant_id_fkey deferrable initially deferred;
                drop policy grants_insert_by_visit on access.grants;
                create policy grants_insert_by_visit on access.grants for insert to sanduleak_app with check (
                    grantee_id = access.current_user_id() and kind = 'visita' and level = 'tudo' and revoked_at is null
                    and exists (select 1 from access.visit_links v
                                where v.token_hash = access.visit_token() and v.cancelled_at is null and v.expires_at > now()
                                  and v.opened_at is not null and v.bound_device_id is not null
                                  and v.visitor_id = access.current_user_id() and v.grant_id = grants.id
                                  and v.child_id = grants.child_id and v.created_by = grants.granted_by
                                  and v.expires_at = grants.expires_at));

                -- R3-5: quem enviou ou quem validou. Colunas da linha nova qualificadas (sem isso, o nome resolve para a
                -- tabela da subconsulta). O using de pages_update também vale para o "for share of p" de DecidirLeitura,
                -- por isso não filtra página já confirmada (o 409 de página confirmada sai do handler).
                drop policy pages_update on documents.pages;
                create policy pages_update on documents.pages for update to sanduleak_app
                    using (exists (select 1 from documents.documents d
                                   where d.id = documents.pages.document_id
                                     and (d.uploaded_by = access.current_user_id()
                                          or exists (select 1 from documents.validations v
                                                     where v.document_id = d.id and v.validated_by = access.current_user_id()))))
                    with check (confirmed_by = access.current_user_id() and confirmed_at is not null);

                drop policy documents_update on documents.documents;
                create policy documents_update on documents.documents for update to sanduleak_app using (
                    uploaded_by = access.current_user_id()
                    or exists (select 1 from documents.validations v
                               where v.document_id = documents.documents.id and v.validated_by = access.current_user_id()));

                drop policy entries_insert on timeline.entries;
                create policy entries_insert on timeline.entries for insert to sanduleak_app with check (
                    exists (select 1 from documents.documents d
                            where d.id = timeline.entries.document_id and d.child_id = timeline.entries.child_id
                              and d.uploaded_by = timeline.entries.author_id
                              and ((timeline.entries.kind <> 'manual' and d.status = 'conferido'
                                    and (d.uploaded_by = access.current_user_id()
                                         or exists (select 1 from documents.validations v
                                                    where v.document_id = d.id and v.validated_by = access.current_user_id())))
                                   or (timeline.entries.kind = 'manual' and d.status = 'sem_leitura_automatica'
                                       and timeline.entries.author_id = access.current_user_id()))));
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy entries_insert on timeline.entries;
                create policy entries_insert on timeline.entries for insert to sanduleak_app with check (
                    exists (select 1 from documents.documents d
                            where d.id = timeline.entries.document_id and d.child_id = timeline.entries.child_id
                              and d.uploaded_by = timeline.entries.author_id
                              and ((timeline.entries.kind <> 'manual' and d.status = 'conferido')
                                   or (timeline.entries.kind = 'manual' and d.status = 'sem_leitura_automatica'
                                       and timeline.entries.author_id = access.current_user_id()))));
                drop policy documents_update on documents.documents;
                create policy documents_update on documents.documents for update to sanduleak_app using (
                    uploaded_by = access.current_user_id() or access.level_of(child_id) = 'guardian'
                    or exists (select 1 from documents.validations v
                               where v.document_id = documents.documents.id and v.validated_by = access.current_user_id()));
                drop policy pages_update on documents.pages;
                create policy pages_update on documents.pages for update to sanduleak_app
                    using (exists (select 1 from documents.documents d where d.id = document_id));

                drop policy grants_insert_by_visit on access.grants;
                create policy grants_insert_by_visit on access.grants for insert to sanduleak_app with check (
                    grantee_id = access.current_user_id() and kind = 'visita' and level = 'tudo' and revoked_at is null
                    and exists (select 1 from access.visit_links v
                                where v.token_hash = access.visit_token() and v.cancelled_at is null
                                  and v.child_id = grants.child_id and v.created_by = grants.granted_by
                                  and v.expires_at = grants.expires_at));
                alter table access.visit_links alter constraint visit_links_grant_id_fkey not deferrable;
                drop policy grants_insert_by_invite on access.grants;
                create policy grants_insert_by_invite on access.grants for insert to sanduleak_app with check (
                    grantee_id = access.current_user_id() and kind = 'convite' and revoked_at is null
                    and exists (select 1 from access.invites i
                                where i.token_hash = access.invite_token() and i.accepted_by = access.current_user_id()
                                  and i.child_id = grants.child_id and i.level = grants.level
                                  and i.created_by = grants.granted_by));
                alter table access.invites drop column grant_id;

                drop policy recipients_insert on alerts.recipients;
                create policy recipients_insert on alerts.recipients for insert to sanduleak_app with check (
                    author_id = access.current_user_id() and access.level_of(child_id) is not null);
                drop function access.alert_matches(uuid, uuid, uuid);
                revoke select (author_id) on alerts.alerts from sanduleak_policy;

                drop function access.existing_child(uuid);
                revoke select (id) on children.children from sanduleak_policy;
                """);
        }
    }
}
