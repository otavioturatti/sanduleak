-- Papéis do banco (v3, seção 15). Rodado uma vez, como superusuário, com psql -v:
--   banco, senha_owner, senha_app, senha_worker, senha_review, senha_audit
-- Nenhum papel da aplicação é superusuário nem tem BYPASSRLS; só o owner é dono das tabelas.
\set ON_ERROR_STOP on

create role sanduleak_owner login password :'senha_owner' nosuperuser nobypassrls;
create role sanduleak_app login password :'senha_app' nosuperuser nobypassrls nocreatedb nocreaterole;
create role sanduleak_worker login password :'senha_worker' nosuperuser nobypassrls nocreatedb nocreaterole;
create role sanduleak_review login password :'senha_review' nosuperuser nobypassrls nocreatedb nocreaterole;
create role sanduleak_audit_reader login password :'senha_audit' nosuperuser nobypassrls nocreatedb nocreaterole;

-- Dono só das funções de política (access.level_of, access.is_school). Sem login. Precisa de BYPASSRLS
-- para ler guardians e grants de dentro das políticas sem cair em recursão; não tem outro privilégio.
create role sanduleak_policy nologin nosuperuser bypassrls nocreatedb nocreaterole;
grant sanduleak_policy to sanduleak_owner;

alter database :"banco" owner to sanduleak_owner;
revoke all on database :"banco" from public;
grant connect on database :"banco" to sanduleak_app, sanduleak_worker, sanduleak_review, sanduleak_audit_reader;

alter schema public owner to sanduleak_owner;
revoke all on schema public from public;
