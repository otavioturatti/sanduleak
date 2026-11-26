using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>Contas, links de entrada, sessões e aparelhos (v3, seções 7 e 15). Sem senha.</summary>
    public partial class Identidade : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table identity.users (
                    id                uuid        primary key,
                    kind              text        not null check (kind in ('responsavel', 'profissional', 'escola', 'instrutor', 'visitante', 'revisor')),
                    display_name      text        check (length(display_name) <= 200),
                    email             text        not null unique check (length(email) <= 254),
                    phone             text        not null check (phone ~ '^\+?[0-9]{10,15}$'),
                    ingestion_account text        not null unique check (ingestion_account ~ '^[0-9a-f]{32}$'),
                    created_at        timestamptz not null
                );

                create table identity.login_tokens (
                    token_hash bytea       primary key check (length(token_hash) = 32),
                    email      text        not null,
                    phone      text        not null,
                    created_at timestamptz not null,
                    expires_at timestamptz not null,
                    used_at    timestamptz
                );
                create index ix_login_tokens_email_created on identity.login_tokens (email, created_at);

                create table identity.sessions (
                    id_hash        bytea       primary key check (length(id_hash) = 32),
                    user_id        uuid        not null references identity.users (id) on delete restrict,
                    device_id      text        not null,
                    created_at     timestamptz not null,
                    expires_at     timestamptz not null,
                    strong_auth_at timestamptz,
                    revoked_at     timestamptz
                );
                create index ix_sessions_user on identity.sessions (user_id);

                create table identity.devices (
                    user_id      uuid        not null references identity.users (id) on delete restrict,
                    device_id    text        not null check (device_id ~ '^[A-Za-z0-9_-]{1,64}$'),
                    trusted_at   timestamptz,
                    last_seen_at timestamptz not null,
                    primary key (user_id, device_id)
                );

                grant select, insert, update on identity.users, identity.login_tokens, identity.sessions, identity.devices
                    to sanduleak_app;
                grant select (id, email, phone) on identity.users to sanduleak_worker;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table identity.devices, identity.sessions, identity.login_tokens, identity.users;");
        }
    }
}
