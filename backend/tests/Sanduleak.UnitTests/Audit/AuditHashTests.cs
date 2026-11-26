using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Audit;
using Sanduleak.Core.Shared;

namespace Sanduleak.UnitTests.Audit;

public sealed class AuditHashTests
{
    private static readonly byte[] Prev = new byte[32];
    private static readonly DateTimeOffset At = new(2026, 11, 25, 12, 0, 0, TimeSpan.Zero);
    private static readonly AuditEntry Entry = new(
        new UserId(Guid.Parse("01938000-0000-7000-8000-000000000001")),
        new ChildId(Guid.Parse("01938000-0000-7000-8000-000000000002")),
        "documento.enviar", "doc-1", AuditResult.Permitido);

    [Fact]
    public void Given_same_inputs_When_hashing_twice_Then_same_32_byte_hash()
    {
        var first = AuditHash.Compute(Prev, 1, At, Entry);
        var second = AuditHash.Compute(Prev, 1, At, Entry);

        Assert.Equal(32, first.Length);
        Assert.Equal(first, second);
    }

    public static TheoryData<string> Campos => ["prev", "seq", "at", "actor", "child", "action", "target", "result"];

    [Theory]
    [MemberData(nameof(Campos))]
    public void Given_one_field_changed_When_hashing_Then_hash_changes(string campo)
    {
        var original = AuditHash.Compute(Prev, 1, At, Entry);

        var changed = campo switch
        {
            "prev" => AuditHash.Compute(Enumerable.Repeat((byte)1, 32).ToArray(), 1, At, Entry),
            "seq" => AuditHash.Compute(Prev, 2, At, Entry),
            "at" => AuditHash.Compute(Prev, 1, At.AddTicks(10), Entry),
            "actor" => AuditHash.Compute(Prev, 1, At, Entry with { Actor = null }),
            "child" => AuditHash.Compute(Prev, 1, At, Entry with { Child = null }),
            "action" => AuditHash.Compute(Prev, 1, At, Entry with { Action = "documento.ver" }),
            "target" => AuditHash.Compute(Prev, 1, At, Entry with { Target = "doc-2" }),
            _ => AuditHash.Compute(Prev, 1, At, Entry with { Result = AuditResult.Negado }),
        };

        Assert.NotEqual(original, changed);
    }

    [Fact]
    public void Given_fields_that_would_concatenate_equally_When_hashing_Then_hashes_differ()
    {
        // "ab" + "c" e "a" + "bc" não podem dar o mesmo hash: os campos têm separador.
        var a = AuditHash.Compute(Prev, 1, At, Entry with { Action = "ab", Target = "c" });
        var b = AuditHash.Compute(Prev, 1, At, Entry with { Action = "a", Target = "bc" });

        Assert.NotEqual(a, b);
    }
}
