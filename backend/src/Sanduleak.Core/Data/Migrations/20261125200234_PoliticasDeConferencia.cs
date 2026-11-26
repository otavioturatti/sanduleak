using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Segunda barreira da conferência igual à matriz (ConfirmarLeitura = só os próprios): decide e confirma só quem
    /// enviou o documento, e a leitura tem de ser desse documento e dessa criança. Vale para o autor revogado (D69).
    /// As colunas da linha nova vão qualificadas (results.x): sem isso, o nome resolve para a tabela da subconsulta.
    /// </summary>
    public partial class PoliticasDeConferencia : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy results_insert on exams.results;
                create policy results_insert on exams.results for insert to sanduleak_app with check (
                    confirmed_by = access.current_user_id()
                    and exists (select 1 from documents.documents d join exams.readings r on r.document_id = d.id
                                where d.id = results.document_id and r.id = results.reading_id
                                  and d.child_id = results.child_id and d.uploaded_by = access.current_user_id()));

                drop policy decisions_write on exams.decisions;
                create policy decisions_write on exams.decisions for insert to sanduleak_app with check (
                    decided_by = access.current_user_id()
                    and exists (select 1 from exams.readings r join documents.documents d on d.id = r.document_id
                                where r.id = decisions.reading_id and d.uploaded_by = access.current_user_id()));
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy results_insert on exams.results;
                create policy results_insert on exams.results for insert to sanduleak_app with check (
                    confirmed_by = access.current_user_id() and access.level_of(child_id) is not null);
                drop policy decisions_write on exams.decisions;
                create policy decisions_write on exams.decisions for insert to sanduleak_app
                    with check (decided_by = access.current_user_id() and exists (select 1 from exams.readings r where r.id = reading_id));
                """);
        }
    }
}
