using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// A família descarta um documento que associou à criança errada por engano, mesmo sem ter enviado
    /// (Documents/Descartar/DescartarDocumento.cs). A política documents_update de BarreiraDoBancoNoAcesso (R3-5)
    /// só deixa quem enviou ou validou mudar documents.documents: sem esta política, a UPDATE da família não
    /// autora era filtrada pela RLS, a resposta continuava 204 e o laudo não era descartado de fato.
    /// Política nova, permissiva, só para a transição a "descartado": a condição de negócio (estado do documento,
    /// página já confirmada, registro à mão) já é conferida no handler antes da UPDATE.
    /// </summary>
    public partial class DescarteDaFamilia : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                create policy documents_update_discard_by_guardian on documents.documents for update to sanduleak_app
                    using (access.level_of(child_id) = 'guardian')
                    with check (status = 'descartado' and access.level_of(child_id) = 'guardian');
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop policy documents_update_discard_by_guardian on documents.documents;");
        }
    }
}
