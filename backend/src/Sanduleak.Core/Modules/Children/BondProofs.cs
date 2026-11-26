using Microsoft.AspNetCore.Http;
using Sanduleak.Core.Modules.Review.Contracts;
using Sanduleak.Core.Shared;

namespace Sanduleak.Core.Modules.Children;

/// <summary>
/// As duas provas de vínculo (D67): certidão e documento do responsável, PDF, JPEG ou PNG pela assinatura, até 10 MB
/// cada. Guardadas no armazenamento S3 sem abrir e sem o nome do arquivo. Usado na criação e no segundo responsável.
/// </summary>
internal static class BondProofs
{
    public const long MaxBytes = 10 * 1024 * 1024;
    private static readonly string[] Fields = ["certidao", "documentoResponsavel"];

    /// <summary>Confere as duas antes de subir qualquer uma. Devolve o erro, ou nulo e a lista pronta para subir.</summary>
    public static async Task<(string? Error, List<(IFormFile File, string ContentType)> Files)> ValidateAsync(
        IFormCollection form, CancellationToken ct)
    {
        var files = new List<(IFormFile, string)>();
        foreach (var field in Fields)
        {
            var file = form.Files[field];
            if (file is null || file.Length is 0 or > MaxBytes)
            {
                return ("As duas provas são obrigatórias, com até 10 MB cada.", files);
            }

            var head = new byte[8];
            await using (var s = file.OpenReadStream())
            {
                await s.ReadAtLeastAsync(head, head.Length, throwOnEndOfStream: false, ct);
            }

            var type = FileSignature.ContentType(head);
            if (type is null)
            {
                return ("As provas precisam ser PDF, JPEG ou PNG.", files);
            }

            files.Add((file, type));
        }

        return (null, files);
    }

    public static async Task<List<string>> UploadAsync(
        IObjectStorage storage, List<(IFormFile File, string ContentType)> files, CancellationToken ct)
    {
        var keys = new List<string>();
        foreach (var (file, type) in files)
        {
            await using var s = file.OpenReadStream();
            keys.Add(await storage.PutAsync(ReviewBuckets.Vinculo, s, type, ct));
        }

        return keys;
    }
}
