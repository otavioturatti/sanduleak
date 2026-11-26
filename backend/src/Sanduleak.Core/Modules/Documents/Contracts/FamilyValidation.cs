using Microsoft.Extensions.Configuration;

namespace Sanduleak.Core.Modules.Documents.Contracts;

/// <summary>
/// Validação de documento da família (D17 contra D75). Interruptor Documentos:ExigirValidacaoDocumentoFamilia, desligado
/// por padrão (D75: a família confirma o próprio laudo). Ligado, documento de origem família não mostra leituras nem
/// aceita decisão ou confirmação até um profissional com nível tudo validar.
/// </summary>
public static class FamilyValidation
{
    public const string Key = "Documentos:ExigirValidacaoDocumentoFamilia";

    /// <summary>SQL (documento com alias "d"): verdadeiro quando o documento é da família e ninguém validou.</summary>
    public const string NotValidatedSql =
        "(d.source = 'familia' and not exists (select 1 from documents.validations v where v.document_id = d.id))";

    /// <summary>SQL (documento "d", pessoa no parâmetro @u): a pessoa validou este documento.</summary>
    public const string ValidatedByUserSql =
        "exists (select 1 from documents.validations v where v.document_id = d.id and v.validated_by = @u)";

    public static bool Required(IConfiguration config) =>
        string.Equals(config?[Key], "true", StringComparison.OrdinalIgnoreCase);
}
