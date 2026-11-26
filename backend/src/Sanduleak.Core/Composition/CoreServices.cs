using Microsoft.Extensions.DependencyInjection;
using Sanduleak.Core.Modules.Access;
using Sanduleak.Core.Modules.Access.Contracts;
using Sanduleak.Core.Modules.Access.Policy;
using Sanduleak.Core.Modules.Audit;
using Sanduleak.Core.Modules.Audit.Contracts;
using Sanduleak.Core.Modules.Identity.CodigoPessoal;
using Sanduleak.Core.Modules.Identity.Contracts;
using Sanduleak.Core.Modules.Notifications;
using Sanduleak.Core.Modules.Notifications.Contracts;
using Sanduleak.Core.Modules.Review;
using Sanduleak.Core.Modules.Review.Contracts;
using Sanduleak.Core.Modules.Timeline;
using Sanduleak.Core.Modules.Timeline.Contracts;

namespace Sanduleak.Core.Composition;

/// <summary>Registro dos serviços dos módulos por pedido. Fica fora de Modules: é o único lugar que liga todos.</summary>
public static class CoreServices
{
    public static IServiceCollection AddSanduleakCore(this IServiceCollection services)
    {
        services.AddScoped<IAuditLog, AuditLog>();
        services.AddScoped<IOutbox, Outbox>();
        services.AddScoped<IAccessPolicy, AccessPolicy>();
        services.AddScoped<IChildResolver, ChildResolver>();
        services.AddScoped<IReviewQueue, ReviewQueue>();
        services.AddScoped<ITimeline, TimelineWriter>();
        services.AddScoped<IPersonalCodeDirectory, PersonalCodeDirectory>();
        services.AddScoped<ISessionStarter, Sanduleak.Core.Modules.Identity.SessionStarter>();
        return services;
    }
}
