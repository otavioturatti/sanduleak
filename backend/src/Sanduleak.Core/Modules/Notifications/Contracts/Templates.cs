namespace Sanduleak.Core.Modules.Notifications.Contracts;

/// <summary>Textos fixos dos avisos. Só os parâmetros listados entram, e nenhum pode quebrar linha.</summary>
public static class Templates
{
    private static readonly Dictionary<NotificationTemplate, (string Text, string[] Parameters)> All = new()
    {
        [NotificationTemplate.LinkDeEntrada] = ("Para entrar no Sanduleak, abra este link em até 15 minutos: {link}", ["link"]),
        [NotificationTemplate.NovidadeNoHistorico] = ("Há uma novidade no histórico. Entre para ver.", []),
        [NotificationTemplate.CodigoDeAparelho] = ("Seu código do Sanduleak: {codigo}. Vale por 10 minutos.", ["codigo"]),
        [NotificationTemplate.CodigoDoDia] = ("Seu código do Sanduleak para baixar arquivos: {codigo}. Vale por 10 minutos.", ["codigo"]),
        [NotificationTemplate.CanalTrocado] = ("Um contato da sua conta no Sanduleak foi trocado. Se não foi você, fale com o time.", []),
        [NotificationTemplate.Convite] = ("Você recebeu um convite para o Sanduleak: {link}", ["link"]),
        [NotificationTemplate.PrimeiroAcesso] = ("Uma pessoa com acesso entrou no histórico pela primeira vez. Entre para ver.", []),
        [NotificationTemplate.UsoDoLinkDeVisita] = ("O link de visita foi usado. Entre para ver.", []),
        [NotificationTemplate.SolicitacaoDecidida] = ("Sua solicitação foi decidida. Entre para ver.", []),
    };

    public static string RawText(NotificationTemplate template) => All[template].Text;

    public static IReadOnlyCollection<string> AllowedParameters(NotificationTemplate template) => All[template].Parameters;

    public static string Render(NotificationTemplate template, IReadOnlyDictionary<string, string> parameters)
    {
        ArgumentNullException.ThrowIfNull(parameters);
        var (text, allowed) = All[template];
        if (parameters.Count != allowed.Length || !allowed.All(parameters.ContainsKey))
        {
            throw new ArgumentException("parâmetros fora do modelo", nameof(parameters));
        }

        foreach (var (key, value) in parameters)
        {
            if (value.Any(char.IsControl))
            {
                throw new ArgumentException("parâmetro com caractere de controle", nameof(parameters));
            }

            text = text.Replace("{" + key + "}", value, StringComparison.Ordinal);
        }

        return text;
    }

    public static string Code(NotificationTemplate template) =>
        string.Concat(template.ToString().Select((c, i) =>
            i > 0 && char.IsUpper(c) ? "_" + char.ToLowerInvariant(c) : char.ToLowerInvariant(c).ToString()));

    public static NotificationTemplate Parse(string code) =>
        Enum.GetValues<NotificationTemplate>().Single(t => Code(t) == code);
}
