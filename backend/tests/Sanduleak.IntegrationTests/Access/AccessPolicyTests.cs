using Microsoft.EntityFrameworkCore;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Access.Policy;
using Sanduleak.Core.Shared;
using Sanduleak.TestKit;

namespace Sanduleak.IntegrationTests.Access;

[Collection(BancoCompartilhado.Name)]
public sealed class AccessPolicyTests(DatabaseFixture db)
{
    private readonly TestData _data = new(db);

    private async Task<AccessDecision> DecideAsync(UserId user, ChildId child, ChildAction action, DateTimeOffset? now = null)
    {
        await using var ctx = db.CreateAppContext(user);
        await using var tx = await ctx.Database.BeginTransactionAsync();
        var clock = new Microsoft.Extensions.Time.Testing.FakeTimeProvider(now ?? DateTimeOffset.UtcNow);
        return await new AccessPolicy(ctx, clock).DecideAsync(user, child, action, CancellationToken.None);
    }

    [Fact]
    public async Task Given_guardian_with_approved_bond_When_deciding_any_action_Then_profile_is_responsavel()
    {
        var guardian = await _data.UserAsync("responsavel");
        var child = await _data.ChildAsync(guardian, approved: true);

        var decision = await DecideAsync(guardian, child, ChildAction.EnviarDocumento);

        Assert.Equal(AccessProfile.Responsavel, decision.Profile);
        Assert.Equal(Permission.Sim, decision.Permission);
    }

    [Fact]
    public async Task Given_guardian_with_pending_bond_When_deciding_any_action_Then_Nao()
    {
        var guardian = await _data.UserAsync("responsavel");
        var child = await _data.ChildAsync(guardian, approved: false);

        var decision = await DecideAsync(guardian, child, ChildAction.ResumoECartao);

        Assert.Null(decision.Profile);
        Assert.False(decision.Allowed);
    }

    [Fact]
    public async Task Given_school_user_with_level_tudo_When_deciding_CurvasDeExame_Then_Nao()
    {
        var child = await _data.ChildAsync(await _data.UserAsync("responsavel"), approved: true);
        var school = await _data.UserAsync("escola");
        await _data.GrantAsync(child, school, "tudo");

        var decision = await DecideAsync(school, child, ChildAction.CurvasDeExame);

        Assert.Equal(AccessProfile.Escola, decision.Profile);
        Assert.Equal(Permission.Nao, decision.Permission);
    }

    [Fact]
    public async Task Given_grant_expired_by_clock_When_deciding_Then_profile_is_revogado()
    {
        var child = await _data.ChildAsync(await _data.UserAsync("responsavel"), approved: true);
        var pro = await _data.UserAsync("profissional");
        await _data.GrantAsync(child, pro, "tudo", expiresAt: DateTimeOffset.UtcNow.AddDays(1));

        var decision = await DecideAsync(pro, child, ChildAction.CurvasDeExame, now: DateTimeOffset.UtcNow.AddDays(2));

        Assert.Equal(AccessProfile.Revogado, decision.Profile);
        Assert.Equal(Permission.Nao, decision.Permission);
    }

    [Fact]
    public async Task Given_professional_with_level_essencial_When_deciding_ResumoDosRelatorios_Then_SoProprios()
    {
        var child = await _data.ChildAsync(await _data.UserAsync("responsavel"), approved: true);
        var pro = await _data.UserAsync("profissional");
        await _data.GrantAsync(child, pro, "essencial");

        var decision = await DecideAsync(pro, child, ChildAction.ResumoDosRelatorios);

        Assert.Equal(AccessProfile.ProfissionalEssencial, decision.Profile);
        Assert.Equal(Permission.SoProprios, decision.Permission);
    }

    [Fact]
    public async Task Given_user_without_link_to_child_When_deciding_Then_null_profile_and_Nao()
    {
        var child = await _data.ChildAsync(await _data.UserAsync("responsavel"), approved: true);
        var stranger = await _data.UserAsync("profissional");

        var decision = await DecideAsync(stranger, child, ChildAction.ResumoECartao);

        Assert.Null(decision.Profile);
        Assert.False(decision.Allowed);
    }

    [Fact]
    public async Task Given_app_role_of_stranger_When_selecting_children_by_hand_Then_zero_rows()
    {
        // Segunda barreira: SQL escrito à mão, sem passar pela política da aplicação.
        var child = await _data.ChildAsync(await _data.UserAsync("responsavel"), approved: true);
        var stranger = await _data.UserAsync("profissional");
        await using var ctx = db.CreateAppContext(stranger);
        await using var tx = await ctx.Database.BeginTransactionAsync();

        var count = await ctx.Database
            .SqlQueryRaw<long>("select count(*) as \"Value\" from children.children where id = {0}", child.Value)
            .SingleAsync();

        Assert.Equal(0, count);
    }
}
