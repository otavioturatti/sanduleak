using System.Globalization;
using System.Text;

namespace Sanduleak.Core.Modules.Downloads;

/// <summary>
/// PDF só de texto, escrito à mão: Helvetica (uma das 14 fontes padrão, sem arquivo de fonte embutido), Latin-1,
/// páginas A4 de até 48 linhas, conteúdo sem compressão. Basta para a linha do tempo (datas, tipos, autores e
/// situação) e não depende de fonte instalada no contêiner.
/// </summary>
internal static class SimplePdf
{
    private const int LinesPerPage = 48;

    public static byte[] Write(string title, IReadOnlyList<string> lines)
    {
        ArgumentNullException.ThrowIfNull(lines);
        var pages = lines.SelectMany(Wrap).Chunk(LinesPerPage).Select(c => c.ToList()).ToList();
        if (pages.Count == 0)
        {
            pages.Add([]);
        }

        // Objetos: 1 catálogo, 2 páginas, 3 fonte, depois página e conteúdo para cada página.
        var objects = new List<string>
        {
            "<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [" + string.Join(' ', pages.Select((_, i) => $"{4 + (i * 2)} 0 R")) + $"] /Count {pages.Count} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        };
        for (var i = 0; i < pages.Count; i++)
        {
            var content = Content(i == 0 ? title : null, pages[i]);
            objects.Add($"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + (i * 2)} 0 R >>");
            objects.Add($"<< /Length {Encoding.Latin1.GetByteCount(content)} >>\nstream\n{content}\nendstream");
        }

        var pdf = new StringBuilder("%PDF-1.4\n");
        var offsets = new List<int>();
        for (var i = 0; i < objects.Count; i++)
        {
            offsets.Add(Encoding.Latin1.GetByteCount(pdf.ToString()));
            pdf.Append(CultureInfo.InvariantCulture, $"{i + 1} 0 obj\n{objects[i]}\nendobj\n");
        }

        var xref = Encoding.Latin1.GetByteCount(pdf.ToString());
        pdf.Append(CultureInfo.InvariantCulture, $"xref\n0 {objects.Count + 1}\n0000000000 65535 f \n");
        foreach (var offset in offsets)
        {
            pdf.Append(CultureInfo.InvariantCulture, $"{offset:D10} 00000 n \n");
        }

        pdf.Append(CultureInfo.InvariantCulture, $"trailer\n<< /Size {objects.Count + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n");
        return Encoding.Latin1.GetBytes(pdf.ToString());
    }

    /// <summary>
    /// Quebra a linha em pedaços de até 85 caracteres, nas palavras (palavra maior que isso é cortada), com recuo na
    /// continuação. 85 caracteres de Helvetica 10 cabem na largura útil da página A4 mesmo com letras largas.
    /// </summary>
    private static IEnumerable<string> Wrap(string line)
    {
        const int Max = 85;
        const string Indent = "      ";
        var current = new StringBuilder();
        foreach (var word in line.Split(' '))
        {
            var piece = word;
            while (piece.Length > Max - Indent.Length)
            {
                if (current.Length > 0)
                {
                    yield return current.ToString();
                    current.Clear().Append(Indent);
                }

                var room = Max - current.Length;
                yield return current.Append(piece[..room]).ToString();
                current.Clear().Append(Indent);
                piece = piece[room..];
            }

            if (current.Length > 0 && current.Length + 1 + piece.Length > Max)
            {
                yield return current.ToString();
                current.Clear().Append(Indent);
            }

            if (current.Length > 0 && current.ToString() != Indent)
            {
                current.Append(' ');
            }

            current.Append(piece);
        }

        yield return current.ToString();
    }

    private static string Content(string? title, List<string> lines)
    {
        var text = new StringBuilder("BT\n/F1 10 Tf\n14 TL\n50 800 Td\n");
        if (title is not null)
        {
            text.Append("/F1 14 Tf\n(").Append(Escape(title)).Append(") Tj\nT*\nT*\n/F1 10 Tf\n");
        }

        foreach (var line in lines)
        {
            text.Append('(').Append(Escape(line)).Append(") Tj\nT*\n");
        }

        return text.Append("ET").ToString();
    }

    /// <summary>Só Latin-1 imprimível; parênteses e barra escapados; o resto vira "?".</summary>
    private static string Escape(string value)
    {
        var escaped = new StringBuilder(value.Length);
        foreach (var c in value)
        {
            if (c is '(' or ')' or '\\')
            {
                escaped.Append('\\').Append(c);
            }
            else
            {
                escaped.Append(c is >= ' ' and <= '~' or >= ' ' and <= 'ÿ' ? c : '?');
            }
        }

        return escaped.ToString();
    }
}
