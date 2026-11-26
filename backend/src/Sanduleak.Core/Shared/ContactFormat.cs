using System.Text.RegularExpressions;

namespace Sanduleak.Core.Shared;

/// <summary>Formato do e-mail (minúsculo, até 254) e do celular (10 a 15 dígitos, "+" opcional), iguais aos do banco.</summary>
public static partial class ContactFormat
{
    public static string? NormalizeEmail(string? raw)
    {
        var email = raw?.Trim().ToLowerInvariant();
        return email is { Length: <= 254 } && Email().IsMatch(email) ? email : null;
    }

    public static string? NormalizePhone(string? raw)
    {
        var phone = raw?.Trim();
        return phone is not null && Phone().IsMatch(phone) ? phone : null;
    }

    [GeneratedRegex(@"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
    private static partial Regex Email();

    [GeneratedRegex(@"^\+?[0-9]{10,15}$")]
    private static partial Regex Phone();
}
