using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using Sanduleak.Core.Modules.Audit.Contracts;

namespace Sanduleak.Core.Modules.Audit;

/// <summary>
/// hash = SHA-256(prev_hash || seq || at || actor || child || action || target || result) (v3, seção 13),
/// campos em UTF-8 separados por 0x1F, <c>at</c> em UTC com microssegundos, nulo como texto vazio.
/// </summary>
public static class AuditHash
{
    public const int Size = 32;
    private const byte Separator = 0x1F;

    public static byte[] Compute(byte[] prevHash, long seq, DateTimeOffset at, AuditEntry entry)
    {
        ArgumentNullException.ThrowIfNull(prevHash);
        ArgumentNullException.ThrowIfNull(entry);
        using var buffer = new MemoryStream();
        buffer.Write(prevHash);
        foreach (var field in Fields(seq, at, entry))
        {
            buffer.WriteByte(Separator);
            buffer.Write(Encoding.UTF8.GetBytes(field));
        }

        return SHA256.HashData(buffer.ToArray());
    }

    /// <summary>O instante como o banco guarda (microssegundos), para o hash bater depois de ler de volta.</summary>
    public static DateTimeOffset Truncate(DateTimeOffset at) =>
        new(at.UtcTicks - (at.UtcTicks % 10), TimeSpan.Zero);

    public static string ResultText(AuditResult result) => result switch
    {
        AuditResult.Permitido => "permitido",
        AuditResult.Negado => "negado",
        _ => "falhou",
    };

    private static IEnumerable<string> Fields(long seq, DateTimeOffset at, AuditEntry e)
    {
        yield return seq.ToString(CultureInfo.InvariantCulture);
        yield return Truncate(at).UtcDateTime.ToString("yyyy-MM-dd'T'HH:mm:ss.ffffff'Z'", CultureInfo.InvariantCulture);
        yield return e.Actor?.Value.ToString() ?? string.Empty;
        yield return e.Child?.Value.ToString() ?? string.Empty;
        yield return e.Action;
        yield return e.Target ?? string.Empty;
        yield return ResultText(e.Result);
    }
}
