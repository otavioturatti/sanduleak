using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>Registro de acessos só de acréscimo e encadeado (D39, v3 seção 13).</summary>
    public partial class RegistroDeAcessos : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table audit.events (
                    chain_id  uuid        not null,
                    seq       bigint      not null check (seq >= 1),
                    at        timestamptz not null,
                    actor     uuid,
                    child     uuid,
                    action    text        not null check (length(action) between 1 and 100),
                    target    text        check (length(target) <= 200),
                    result    text        not null check (result in ('permitido', 'negado', 'falhou')),
                    prev_hash bytea       not null check (length(prev_hash) = 32),
                    hash      bytea       not null check (length(hash) = 32),
                    primary key (chain_id, seq)
                );
                create index ix_events_child_at on audit.events (child, at);
                create index ix_events_actor_at on audit.events (actor, at);

                create table audit.chain_heads (
                    chain_id  uuid   primary key,
                    last_seq  bigint not null,
                    last_hash bytea  not null check (length(last_hash) = 32)
                );

                grant insert on audit.events to sanduleak_app, sanduleak_worker;
                grant select, insert, update on audit.chain_heads to sanduleak_app, sanduleak_worker;
                grant select on audit.events, audit.chain_heads to sanduleak_audit_reader;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table audit.chain_heads; drop table audit.events;");
        }
    }
}
