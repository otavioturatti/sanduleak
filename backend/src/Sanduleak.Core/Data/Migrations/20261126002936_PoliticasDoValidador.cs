using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Revisão final do Plano 3: quem validou o documento da família (D17) também passa nas políticas de update. Sem isso
    /// a confirmação dele não levava o documento a conferido (update afetava 0 linhas) e mudar a decisão de uma leitura
    /// já decidida pela família dava 42501.
    /// </summary>
    public partial class PoliticasDoValidador : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy documents_update on documents.documents;
                create policy documents_update on documents.documents for update to sanduleak_app using (
                    uploaded_by = access.current_user_id() or access.level_of(child_id) = 'guardian'
                    or exists (select 1 from documents.validations v
                               where v.document_id = documents.documents.id and v.validated_by = access.current_user_id()));

                drop policy decisions_change on exams.decisions;
                create policy decisions_change on exams.decisions for update to sanduleak_app using (
                    exists (select 1 from exams.readings r join documents.documents d on d.id = r.document_id
                            where r.id = exams.decisions.reading_id
                              and (d.uploaded_by = access.current_user_id()
                                   or exists (select 1 from documents.validations v
                                              where v.document_id = d.id and v.validated_by = access.current_user_id()))))
                    with check (decided_by = access.current_user_id());
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop policy decisions_change on exams.decisions;
                create policy decisions_change on exams.decisions for update to sanduleak_app
                    using (decided_by = access.current_user_id());
                drop policy documents_update on documents.documents;
                create policy documents_update on documents.documents for update to sanduleak_app using (
                    uploaded_by = access.current_user_id() or access.level_of(child_id) = 'guardian');
                """);
        }
    }
}
