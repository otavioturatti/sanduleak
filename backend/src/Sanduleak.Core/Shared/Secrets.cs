using System.Security.Cryptography;
using System.Text;

namespace Sanduleak.Core.Shared;

/// <summary>Tokens aleatórios para links e sessões, e códigos de 6 dígitos. No banco, só o hash (D66).</summary>
public static class Secrets
{
    public static string NewToken() => Base64Url(RandomNumberGenerator.GetBytes(32));

    public static byte[] Hash(string token) => SHA256.HashData(Encoding.UTF8.GetBytes(token));

    /// <summary>Chave opaca de conta para as cotas do motor: 32 hexadecimais, sem dado pessoal.</summary>
    public static string NewIngestionAccount() => RandomNumberGenerator.GetHexString(32, lowercase: true);

    /// <summary>Código de 6 dígitos com zeros à esquerda.</summary>
    public static string NewCode() =>
        RandomNumberGenerator.GetInt32(0, 1_000_000).ToString("D6", System.Globalization.CultureInfo.InvariantCulture);

    /// <summary>
    /// Hash do código salgado com um segredo que o banco não guarda (token do link, do convite ou da sessão):
    /// quem lê o banco não consegue testar o milhão de códigos sem esse segredo.
    /// </summary>
    public static byte[] CodeHash(string secret, string code) => SHA256.HashData(Encoding.UTF8.GetBytes(secret + ":" + code));

    public static bool CodeMatches(string secret, string? code, byte[] stored) =>
        code is { Length: 6 } && code.All(char.IsAsciiDigit) && CryptographicOperations.FixedTimeEquals(CodeHash(secret, code), stored);

    /// <summary>Índice de contato (e-mail ou celular já normalizado): HMAC-SHA-256 com a chave de fora do banco.</summary>
    public static byte[] ContactIndex(string key, string contact) =>
        HMACSHA256.HashData(Encoding.UTF8.GetBytes(key), Encoding.UTF8.GetBytes(contact));

    private static string Base64Url(byte[] bytes) =>
        Convert.ToBase64String(bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_');
}
