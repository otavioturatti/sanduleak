using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Prova de vínculo a apagar (D67, revisão final do Plano 3): a decisão grava as chaves aqui na mesma transação; depois
    /// do commit o S3 apaga e a linha sai. Se o S3 falhar, a chave continua registrada e sai na próxima decisão. Nenhuma
    /// certidão fica no armazenamento sem chave conhecida.
    /// </summary>
    public partial class ProvaAApagar : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create table review.evidence_purge (
                    bucket     text        not null check (length(bucket) between 1 and 63),
                    key        text        not null check (length(key) between 1 and 200),
                    created_at timestamptz not null,
                    primary key (bucket, key)
                );
                grant select, insert, delete on review.evidence_purge to sanduleak_review;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop table review.evidence_purge;");
        }
    }
}
