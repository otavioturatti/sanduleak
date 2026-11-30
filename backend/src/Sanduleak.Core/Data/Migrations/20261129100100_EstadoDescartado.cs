using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Novo estado terminal "descartado" (nunca DELETE físico): quem enviou, ou a família por engano, descarta um
    /// documento que ainda não foi confirmado. A restrição de valores aceitos é recriada pelo nome, qualquer que seja,
    /// porque o Postgres nomeia a restrição original sozinho.
    /// </summary>
    public partial class EstadoDescartado : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                do $$
                declare nome_da_restricao text;
                begin
                    select conname into nome_da_restricao
                    from pg_constraint
                    where conrelid = 'documents.documents'::regclass
                      and contype = 'c'
                      and pg_get_constraintdef(oid) like '%recebido%'
                      and pg_get_constraintdef(oid) like '%status%';
                    if nome_da_restricao is not null then
                        execute format('alter table documents.documents drop constraint %I', nome_da_restricao);
                    end if;
                end $$;

                alter table documents.documents add constraint documents_status_check check (status in (
                    'recebido', 'limpando', 'aguardando_leitura', 'lendo', 'aguardando_conferencia', 'sem_leitura_automatica',
                    'conferido', 'nao_confirmado', 'recusado', 'indisponivel_no_motor', 'descartado'));
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                alter table documents.documents drop constraint documents_status_check;
                alter table documents.documents add constraint documents_status_check check (status in (
                    'recebido', 'limpando', 'aguardando_leitura', 'lendo', 'aguardando_conferencia', 'sem_leitura_automatica',
                    'conferido', 'nao_confirmado', 'recusado', 'indisponivel_no_motor'));
                """);
        }
    }
}
