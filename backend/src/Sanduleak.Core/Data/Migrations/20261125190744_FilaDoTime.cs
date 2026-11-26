using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>Fila de conferência do time, vínculo e selo (D64, D67). O revisor não vê histórico de criança.</summary>
    public partial class FilaDoTime : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table review.queue (
                    id            uuid        primary key,
                    kind          text        not null check (kind in ('vinculo', 'selo')),
                    child_id      uuid        references children.children (id) on delete restrict,
                    subject_id    uuid        not null references identity.users (id) on delete restrict,
                    evidence_keys text[]      not null default '{}',
                    status        text        not null default 'pendente' check (status in ('pendente', 'aprovado', 'recusado')),
                    created_at    timestamptz not null,
                    decided_by    uuid        references identity.users (id),
                    decided_at    timestamptz,
                    basis         text        check (length(basis) <= 500)
                );
                create index ix_queue_pending on review.queue (created_at) where status = 'pendente';
                create index ix_queue_child on review.queue (child_id);

                grant insert on review.queue to sanduleak_app;
                grant select, update on review.queue to sanduleak_review;

                -- O revisor decide o vínculo e grava o evento; não lê nome, nascimento nem nada da criança.
                grant usage on schema children, audit to sanduleak_review;
                grant select (child_id, user_id, proof_result), update (proof_result, proof_checked_by, proof_checked_at)
                    on children.guardians to sanduleak_review;
                create policy guardians_review on children.guardians for all to sanduleak_review using (true) with check (true);
                grant insert on audit.events to sanduleak_review;
                grant select, insert, update on audit.chain_heads to sanduleak_review;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy guardians_review on children.guardians;
                drop table review.queue;
                """);
        }
    }
}
