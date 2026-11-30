// As palavras da sessão: o título da aba do navegador em cada tela da casa da criança, o aviso de saída por falta de
// uso e o que a tela de entrar diz quando a sessão caiu com texto por guardar. Nada aqui fala de laudo, exame ou valor
// para a escola: o título da aba da escola não leva o nome da criança nem palavra de saúde.

/**
 * O nome de cada tela da casa da criança na aba do navegador. Com nome: "Benício: Linha do tempo | Sanduleak". Na
 * escola e no nível essencial, sem o nome da criança: o computador pode ser de uso comum, e o histórico do navegador
 * guarda o título. Nunca nome de exame nem valor.
 */
export const TITULO_DA_ABA = {
  linhaDoTempo: 'Linha do tempo',
  registro: 'Registro',
  sobre: 'Sobre a criança',
  enviar: 'Enviar documento',
  laudo: 'Laudo',
  conferirLaudo: 'Conferir laudo',
  exames: 'Exames',
  escola: 'Página da escola',
  novaObservacao: 'Nova observação',
  observacoes: 'As suas observações',
} as const

export const SAIDA_POR_FALTA_DE_USO = {
  titulo: 'A entrada vai fechar',
  parada: (primeiroNome: string | null) =>
    primeiroNome
      ? `Esta página está parada há um tempo. Para ninguém mais abrir a página de ${primeiroNome} neste computador, a entrada fecha sozinha em 1 minuto.`
      : 'Esta página está parada há um tempo. Para ninguém mais abrir as crianças da sua conta neste computador, a entrada fecha sozinha em 1 minuto.',
  textoNaoGuardado: 'A observação que você começou ainda não foi guardada. Se a entrada fechar, o texto se perde.',
  continuar: 'Continuar aqui',
  sairAgora: 'Sair agora',
  saindo: 'Saindo',
} as const

export const FIM_DA_SESSAO = {
  textoPerdidoTitulo: 'A entrada fechou antes de a observação ser guardada.',
  textoPerdido: 'O texto não ficou guardado em lugar nenhum. Entre de novo para escrever.',
  saidaPendenteTitulo: (aparelho: 'computador' | 'celular') => `A entrada talvez ainda esteja aberta neste ${aparelho}.`,
  saidaPendente: 'A saída não chegou ao servidor. Quando a conexão voltar, a tela tenta de novo sozinha.',
  tentarSairDeNovo: 'Tentar sair de novo',
  saindo: 'Saindo',
} as const
