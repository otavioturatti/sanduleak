using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// A criança dona de um documento ou leitura, vista por cima da RLS, só para a barreira 1 decidir e registrar a
    /// negação (seção 10: "Negado: 404, com o registro da negação"). Devolve só o child_id; a resposta continua 404.
    /// </summary>
    public partial class CriancaDonaDoRecurso : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                grant usage on schema documents, exams to sanduleak_policy;
                grant select (id, child_id) on documents.documents to sanduleak_policy;
                grant select (id, document_id) on exams.readings to sanduleak_policy;

                create function access.owner_child(p_kind text, p_id uuid) returns uuid
                language sql stable security definer set search_path = pg_catalog as $$
                    select case p_kind
                        when 'documento' then (select d.child_id from documents.documents d where d.id = p_id)
                        when 'leitura' then (select d.child_id from exams.readings r
                                             join documents.documents d on d.id = r.document_id where r.id = p_id)
                    end
                $$;
                alter function access.owner_child(text, uuid) owner to sanduleak_policy;
                revoke execute on function access.owner_child(text, uuid) from public;
                grant execute on function access.owner_child(text, uuid) to sanduleak_app;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                drop function access.owner_child(text, uuid);
                revoke select on documents.documents, exams.readings from sanduleak_policy;
                revoke usage on schema documents, exams from sanduleak_policy;
                """);
        }
    }
}
