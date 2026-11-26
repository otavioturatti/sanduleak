using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace Sanduleak.Core.Data.Migrations
{
    /// <summary>
    /// Uma concessão aberta por pessoa e criança (revisão final do Plano 2): dois cliques ou convite aceito por quem já
    /// tem acesso não deixam uma segunda concessão que sobreviva à revogação da primeira. Concessão vencida pela data é
    /// fechada (revoked_at = expires_at) antes de conceder de novo. Na subida, duplicatas antigas ficam só com a mais nova.
    /// </summary>
    public partial class ConcessaoAtivaUnica : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("""
                update access.grants g set revoked_at = g.expires_at
                where g.revoked_at is null and g.expires_at is not null and g.expires_at <= now();
                update access.grants g set revoked_at = now()
                where g.revoked_at is null
                  and exists (select 1 from access.grants n
                              where n.child_id = g.child_id and n.grantee_id = g.grantee_id and n.revoked_at is null
                                and (n.granted_at, n.id) > (g.granted_at, g.id));
                create unique index ux_grants_open on access.grants (child_id, grantee_id) where revoked_at is null;
                """);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("drop index access.ux_grants_open;");
        }
    }
}
