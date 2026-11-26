using Amazon.Runtime;
using Amazon.S3;
using Amazon.S3.Model;

namespace Sanduleak.Core.Shared;

/// <summary>Armazenamento com interface S3 (cofre: portabilidade só nas interfaces). Chaves sempre sorteadas.</summary>
public interface IObjectStorage
{
    Task<string> PutAsync(string bucket, Stream data, string contentType, CancellationToken ct);

    Task DeleteAsync(string bucket, string key, CancellationToken ct);

    /// <summary>O arquivo e o tipo dele, ou nulo se não existe.</summary>
    Task<StoredObject?> GetAsync(string bucket, string key, CancellationToken ct);

    Task<bool> ExistsAsync(string bucket, string key, CancellationToken ct);
}

public sealed record StoredObject(byte[] Data, string ContentType);

public sealed class S3ObjectStorage : IObjectStorage, IDisposable
{
    private readonly AmazonS3Client _client;

    public S3ObjectStorage(string endpoint, string accessKey, string secretKey)
    {
        _client = new AmazonS3Client(new BasicAWSCredentials(accessKey, secretKey), new AmazonS3Config
        {
            ServiceURL = endpoint,
            ForcePathStyle = true,
            AuthenticationRegion = "us-east-1",
            RequestChecksumCalculation = RequestChecksumCalculation.WHEN_REQUIRED,
            ResponseChecksumValidation = ResponseChecksumValidation.WHEN_REQUIRED,
        });
    }

    public async Task<string> PutAsync(string bucket, Stream data, string contentType, CancellationToken ct)
    {
        await EnsureBucketAsync(bucket, ct);
        var key = Guid.CreateVersion7().ToString("N");
        await _client.PutObjectAsync(new PutObjectRequest
        {
            BucketName = bucket,
            Key = key,
            InputStream = data,
            ContentType = contentType,
            AutoCloseStream = false,
        }, ct);
        return key;
    }

    public async Task DeleteAsync(string bucket, string key, CancellationToken ct) =>
        await _client.DeleteObjectAsync(bucket, key, ct);

    public async Task<StoredObject?> GetAsync(string bucket, string key, CancellationToken ct)
    {
        try
        {
            using var response = await _client.GetObjectAsync(bucket, key, ct);
            using var buffer = new MemoryStream();
            await response.ResponseStream.CopyToAsync(buffer, ct);
            return new StoredObject(buffer.ToArray(), response.Headers.ContentType);
        }
        catch (AmazonS3Exception ex) when (ex.StatusCode == System.Net.HttpStatusCode.NotFound)
        {
            return null;
        }
    }

    public async Task<bool> ExistsAsync(string bucket, string key, CancellationToken ct)
    {
        try
        {
            await _client.GetObjectMetadataAsync(bucket, key, ct);
            return true;
        }
        catch (AmazonS3Exception ex) when (ex.StatusCode == System.Net.HttpStatusCode.NotFound)
        {
            return false;
        }
    }

    public void Dispose() => _client.Dispose();

    private async Task EnsureBucketAsync(string bucket, CancellationToken ct)
    {
        try
        {
            await _client.PutBucketAsync(bucket, ct);
        }
        catch (AmazonS3Exception ex) when (ex.ErrorCode is "BucketAlreadyOwnedByYou" or "BucketAlreadyExists")
        {
        }
    }
}

/// <summary>Tipo do arquivo pelos primeiros bytes, sem abrir (D38): PDF, JPEG ou PNG.</summary>
public static class FileSignature
{
    public static string? ContentType(ReadOnlySpan<byte> head) => head switch
    {
        [0x25, 0x50, 0x44, 0x46, 0x2D, ..] => "application/pdf",
        [0xFF, 0xD8, 0xFF, ..] => "image/jpeg",
        [0x89, 0x50, 0x4E, 0x47, ..] => "image/png",
        _ => null,
    };
}
