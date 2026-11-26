using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Fila do time (D64, D67): selo do profissional em identity.verifications, com quem decidiu, quando e com base em quê,
    /// válido por 12 meses. O papel sanduleak_review lê e decide a fila e grava o selo; não lê nada de criança além do
    /// vínculo. O nome de quem pede o selo fica no item da fila (o revisor não lê identity.users). Um selo pendente por
    /// pessoa. A aplicação só vê se o selo vale, para o "verificado" das respostas.
    /// </summary>
    public partial class FilaDoTimeSelo : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                alter table review.queue add column subject_name text check (length(subject_name) <= 200);
                create unique index ux_queue_seal_pending on review.queue (subject_id) where kind = 'selo' and status = 'pendente';

                create table identity.verifications (
                    id          uuid        primary key,
                    user_id     uuid        not null references identity.users (id) on delete restrict,
                    council     text        not null check (length(council) between 2 and 20),
                    number      text        not null check (length(number) between 1 and 20),
                    uf          text        not null check (uf ~ '^[A-Z]{2}$'),
                    valid_until timestamptz not null,
                    decided_by  uuid        not null references identity.users (id),
                    decided_at  timestamptz not null,
                    basis       text        not null check (length(basis) between 1 and 500),
                    queue_id    uuid        not null references review.queue (id)
                );
                create index ix_verifications_user on identity.verifications (user_id, valid_until desc);

                grant select, insert on identity.verifications to sanduleak_review;
                grant select (user_id, valid_until) on identity.verifications to sanduleak_app;
                grant insert (id, kind, child_id, subject_id, evidence_keys, status, created_at, subject_name) on review.queue to sanduleak_app;
                -- on conflict do nothing do pedido de selo exige leitura das colunas do índice; nada além delas.
                grant select (subject_id, kind, status) on review.queue to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop table identity.verifications;
                drop index review.ux_queue_seal_pending;
                alter table review.queue drop column subject_name;
                """);
        }
    }
}
