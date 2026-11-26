using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// O Worker também leva documento a conferido (página confirmada enquanto o motor lia). Ele grava a entrada da linha
    /// do tempo na mesma transação: insere só para documento conferido, e lê de exams.results só o document_id, para saber
    /// se o documento gerou resultado (revisão final do Plano 2).
    /// </summary>
    public partial class LinhaDoTempoPeloWorker : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                grant usage on schema timeline to sanduleak_worker;
                grant insert on timeline.entries to sanduleak_worker;
                create policy entries_worker_insert on timeline.entries for insert to sanduleak_worker with check (
                    exists (select 1 from documents.documents d
                            where d.id = timeline.entries.document_id and d.child_id = timeline.entries.child_id
                              and d.uploaded_by = timeline.entries.author_id and d.status = 'conferido'));

                grant select (document_id) on exams.results to sanduleak_worker;
                create policy results_worker_read on exams.results for select to sanduleak_worker using (true);
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy results_worker_read on exams.results;
                revoke select (document_id) on exams.results from sanduleak_worker;
                drop policy entries_worker_insert on timeline.entries;
                revoke insert on timeline.entries from sanduleak_worker;
                revoke usage on schema timeline from sanduleak_worker;
                """);
        }
    }
}
