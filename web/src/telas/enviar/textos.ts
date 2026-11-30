// O texto das telas de enviar e conferir, nas palavras de maquetes/10-enviar.html e 20-conferir.html.
// Erros do back e recusas do leitor vêm de src/textos (textoDoErro, textoDaRecusa); aqui fica o que é só deste fluxo.
// Nada aqui fala da saúde da criança: "em dúvida" é sempre sobre a leitura do laudo.
import type { FalhaDoEnvio, ProblemaDoArquivo } from '../../dominio/envio/maquina.ts'
import { plural } from '../../dominio/formatar.ts'
import { ERROS_POR_CODIGO, ERROS_POR_TIPO, type TextoDoErro } from '../../textos/erros.ts'
import { RECUSAS } from '../../textos/recusas.ts'

export const LIMITES_DO_ENVIO = 'PDF de até 50 MB e até 100 páginas.'
export const DEPOIS_DO_ENVIO = 'Depois, o leitor lê o documento. Se algum valor ficar em dúvida, você confere e confirma uma vez.'

export const ESCOLHER = {
  titulo: 'Escolha o documento em PDF',
  tituloTelefone: 'Enviar documento',
  nenhum: 'Nenhum arquivo escolhido. Você vê o arquivo antes de enviar.',
  antes: 'Você vê o arquivo antes de enviar.',
  telefone: 'Escolha o PDF no telefone. Você vê o arquivo antes de enviar.',
  botao: 'Escolher PDF',
  outro: 'Escolher outro PDF',
  oQueEntra: 'O que entra',
  foto: 'Foto do papel ainda não entra: por enquanto, só PDF.',
  whatsapp: 'O PDF chegou pelo WhatsApp? Salve no telefone antes de escolher.',
  soltar: 'Solte o PDF aqui',
  soltarApoio: 'ou clique para escolher no computador',
  soltarAoLado: 'ou solte o arquivo no quadro ao lado',
  soltarAoLadoCurto: 'ou solte no quadro ao lado',
  depoisTelefone: 'Depois de enviar, o leitor lê o documento. Se algum valor ficar em dúvida, você confere e confirma uma vez.',
} as const

/** O arquivo que a tela recusou antes de enviar: o problema, com o nome e o tamanho, e o que fazer. */
export function problemaDoArquivoEscolhido(problema: ProblemaDoArquivo, nome: string, tamanho: string): { titulo: string; texto: string; oQueFazer: string } {
  if (problema === 'grande_demais') {
    return { titulo: 'Este arquivo passa de 50 MB', texto: `${nome} tem ${tamanho}. Nada foi enviado.`, oQueFazer: RECUSAS.grande_demais.oQueFazer }
  }
  if (problema === 'tipo_nao_aceito') {
    return { titulo: 'Este arquivo não é PDF', texto: `${nome} não é PDF. Nada foi enviado.`, oQueFazer: RECUSAS.tipo_nao_aceito.oQueFazer }
  }
  return { titulo: 'Este arquivo está vazio', texto: `${nome} não tem conteúdo. Nada foi enviado.`, oQueFazer: 'Salve o PDF de novo e escolha outra vez.' }
}

export const PREVIA = {
  titulo: 'Confira antes de enviar',
  apoio: (crianca: string) => `Veja se é o documento certo, de ${crianca}.`,
  enviar: 'Enviar',
  trocar: 'Trocar o arquivo',
  trocarCurto: 'Trocar',
  semPrevia: 'Este PDF não traz a página como imagem, e a prévia não abre no aparelho. Confira pelo nome do arquivo antes de enviar.',
  lendoArquivo: 'Abrindo o PDF no aparelho',
  naoVeio: 'A página não veio. Saia e abra o laudo de novo.',
  aindaSemPagina: 'A página aparece aqui quando o leitor terminar de prepará-la.',
} as const

export const ENVIANDO = {
  titulo: 'Enviando o documento',
  apoio: 'Fique nesta tela até o envio terminar.',
  etapa: 'Enviando',
  subindo: (tamanho: string) => `O arquivo de ${tamanho} está subindo.`,
  sair: 'Se fechar o aplicativo agora, o envio para e nada é guardado.',
  depois: 'Depois, o leitor lê página por página.',
} as const

/** O envio que não deu certo: título e o que fazer. Os do leitor vêm de src/textos. */
export function textoDaFalhaDoEnvio(falha: FalhaDoEnvio): TextoDoErro {
  switch (falha) {
    case 'leitor_fora':
      return ERROS_POR_CODIGO.motor_indisponivel
    case 'leitor_ocupado':
      return ERROS_POR_CODIGO.motor_ocupado
    case 'leitor_falhou':
      return ERROS_POR_CODIGO.motor_falhou
    case 'grande_demais':
      return ERROS_POR_CODIGO.grande_demais
    case 'rede':
      return { titulo: 'Sem internet', oQueFazer: 'Confira a internet e tente de novo. O arquivo fica escolhido enquanto esta tela estiver aberta.' }
    case 'sem_sessao':
      return ERROS_POR_TIPO.sem_sessao
    case 'nao_encontrado':
      return { titulo: 'Você não pode enviar documentos para esta criança', oQueFazer: 'Volte à linha do tempo.' }
    case 'outro':
      return ERROS_POR_CODIGO.tamanho_ausente
  }
}

/** A busca do laudo (o documento ou as leituras) falhou ao abrir a tela. */
export const FALHA_DO_LAUDO = 'Não deu para abrir o laudo'

export const FALHA_DO_ENVIO = {
  titulo: 'O envio não foi feito',
  apoio: 'Nenhum documento foi criado. O arquivo continua escolhido nesta tela.',
  tituloRede: 'O envio não terminou',
  apoioRede: 'A conexão caiu no meio do envio.',
  ficaEscolhido: 'O arquivo fica escolhido enquanto esta tela estiver aberta.',
  jaChegou: 'Se o documento já aparecer na linha do tempo, ele chegou: não envie de novo.',
} as const

export const LENDO = {
  titulo: 'Lendo o documento',
  apoio: 'O leitor lê uma página de cada vez. Cada uma pode levar alguns minutos.',
  recebido: 'Recebido',
  preparando: 'Preparando para a leitura',
  preparado: 'Preparado para a leitura',
  aguardando: 'Aguardando leitura',
  aguardandoApoio: (paginas: number | null) =>
    paginas === null ? 'O documento espera a vez do leitor.' : paginas === 1 ? 'A página espera a vez do leitor.' : `As ${paginas} páginas esperam a vez do leitor.`,
  lida: 'lida',
  naoLida: 'não foi lida',
  naoForamLidas: 'não foram lidas',
  aoTerminar: 'Ao terminar, a conferência abre aqui se algum valor ficar em dúvida.',
  podeSair: 'Pode sair desta tela.',
  podeSairTexto:
    'A leitura continua sem você, e o documento já está na linha do tempo. Se algum valor ficar em dúvida, você confere por lá. Se o arquivo for recusado, o motivo também aparece lá.',
  parouTitulo: 'Esta tela parou de consultar',
  parouTexto: 'Nada mudou nos últimos 6 minutos.',
  verSeAndou: 'Ver se a leitura andou',
} as const

export const ESPERA = {
  titulo: 'A leitura ainda não começou',
  apoio: 'O documento foi recebido e está guardado.',
  etapa: 'Esperando o leitor',
  texto: (paginas: number | null) =>
    `Nada mudou nos últimos 6 minutos. ${paginas === null || paginas === 1 ? 'O documento ainda espera a vez.' : `As ${paginas} páginas ainda esperam a vez.`}`,
  semPrevisao: 'Não há previsão de quando a leitura começa. Esta tela parou de consultar.',
  botao: 'Ver se a leitura começou',
  voltarDepois: 'Pode voltar depois.',
  voltarDepoisTexto:
    'Se sair, o documento fica na linha do tempo, aguardando, e a leitura segue sem você nesta tela. Se algum valor ficar em dúvida, você confere por lá.',
} as const

export const RECUSADO = {
  titulo: 'O arquivo não foi aceito',
  apoio: 'Ele fica na linha do tempo só para você, com o motivo.',
  apoioDeOutro: 'O leitor não leu este documento.',
  apagado: (telefone: boolean) =>
    `A cópia que chegou ao leitor foi apagada. O arquivo no seu ${telefone ? 'telefone' : 'computador'} continua com você.`,
  enviarOutro: 'Enviar outro arquivo',
} as const

export const SEM_LEITURA = {
  titulo: 'O leitor não conseguiu ler',
  apoio: 'O documento fica guardado como está, sem valores de exame.',
  apoioTelefone: 'O documento fica guardado, sem valores de exame. Para ele aparecer com tipo e data, preencha.',
  etapa: 'Tipo e data, à mão',
  texto: 'Ele já está na linha do tempo, sem tipo nem data. Preencha com o que está no papel ao lado.',
  tipo: 'Tipo do documento',
  data: 'Data do documento',
  dataAjuda: 'Só os números: o campo põe as barras. Num laudo, a data da coleta.',
  registrar: 'Registrar tipo e data',
  registrando: 'Registrando',
  naoMuda: 'Depois de registrado, não muda.',
  faltaTipo: 'Falta o tipo',
  faltaData: 'Falta a data',
  faltamOsDois: 'Faltam o tipo e a data',
  dataFutura: 'A data vai até hoje.',
  dataErrada: 'Confira a data: dia, mês e ano.',
  soQuemEnviou: 'Só quem enviou registra tipo e data. Enquanto isso, o documento fica na linha do tempo sem tipo nem data.',
  registradoTitulo: 'Tipo e data registrados',
  registradoApoio: 'O documento está na linha do tempo, sem valores de exame.',
  registradoMeta: (data: string) => `Data do documento: ${data}. Registrado à mão.`,
  verLinha: 'Ver na linha do tempo',
} as const

export const AGUARDANDO = {
  apoio: 'Quem enviou ainda vai conferir os valores em dúvida. Depois, eles entram em Exames.',
  fim: 'A conferência é de quem enviou.',
} as const

export const ENCERRADO = {
  naoConfirmadoTitulo: 'Este laudo não foi confirmado',
  indisponivelTitulo: 'Documento indisponível',
} as const

/** Paginas que não foram lidas, numa linha: "Páginas 1 e 2". */
export function listaDePaginas(numeros: readonly number[]): string {
  if (numeros.length === 1) return `Página ${numeros[0]}`
  const ultimos = numeros.slice(-1)
  return `Páginas ${numeros.slice(0, -1).join(', ')} e ${ultimos[0]}`
}

export const CONFERIR = {
  titulo: (n: number) => `${plural(n, 'valor', 'valores')} para conferir`,
  apoioUm: (lidos: number) => `O leitor leu ${plural(lidos, 'valor', 'valores')}. Este ficou em dúvida: confira com o papel ao lado.`,
  apoio: (lidos: number, n: number) => `O leitor leu ${plural(lidos, 'valor', 'valores')}. Estes ${n} ficaram em dúvida: confira com o papel ao lado.`,
  apoioPaginaInteira: (pagina: number) => `A página ${pagina} inteira ficou em dúvida. Confira um valor por vez com o papel.`,
  decididosTitulo: (n: number) => `${plural(n, 'valor decidido', 'valores decididos')}`,
  decididosApoio: 'Falta confirmar o laudo. Até lá, dá para mudar uma decisão.',
  leu: 'O leitor leu',
  referencia: 'Referência impressa no laudo',
  referenciaCurta: 'Referência impressa',
  rotulo: (unidade: string | null) => (unidade ? `Valor que está no laudo, em ${unidade}` : 'Valor que está no laudo'),
  /** No computador o Enter guarda; no telefone a tecla do teclado já diz. */
  ajuda: 'Vírgula ou ponto separam os decimais. Enter guarda.',
  ajudaTelefone: 'Vírgula ou ponto separam os decimais.',
  guardar: 'Guardar',
  guardando: 'Guardando',
  naoEExame: 'Não é exame',
  semGrafico: 'Guardar sem gráfico',
  mudar: 'Mudar',
  abrir: 'Abrir',
  ver: 'Ver',
  fechar: 'Fechar',
  cancelar: 'Cancelar',
  tentarDeNovo: 'Tentar de novo',
  /** "Guardar sem gráfico" manda "não é exame", que é definitivo: o texto diz o que acontece, sem prometer um depois. */
  semUnidade: 'Não sabemos em que unidade este exame fica em Exames. Guardado sem gráfico, o valor fica no laudo e não entra nos gráficos.',
  semUnidadeCurto: 'Unidade de Exames desconhecida. Guardado sem gráfico, o valor fica no laudo e não entra nos gráficos.',
  /** O papel em outra unidade, sem a conversão: a tela não aceita número digitado nesse item. */
  semConversao: (noLaudo: string, emExames: string) =>
    `O laudo traz este valor em ${noLaudo}, e Exames guarda em ${emExames}. A conversão não é feita aqui.`,
  semConversaoCurto: (noLaudo: string, emExames: string) => `No laudo em ${noLaudo}, em Exames em ${emExames}: a conversão não é feita aqui.`,
  convertido: (valor: string) => `O leitor converteu para ${valor}.`,
  semGraficoExplica: 'Guardado sem gráfico, o valor fica no laudo e não entra nos gráficos.',
  certo: 'Certo',
  /** O rótulo do campo quando ele não está na unidade do papel: não afirma que é o valor do laudo. */
  rotuloEm: (unidade: string) => `Valor em ${unidade}`,
  pergunta: (valor: string) => `É ${valor} mesmo?`,
  perguntaTexto: 'Foi este o número que o leitor deixou em dúvida.',
  sim: (valor: string) => `Sim, guardar ${valor}`,
  /** Um ponto com três casas: a tela não escolhe; as duas leituras são respostas de mesmo peso. */
  pontoPergunta: 'O ponto separa decimais ou milhares?',
  pontoTexto: 'Confira no laudo como o número está escrito.',
  guardarLeitura: (valor: string) => `Guardar ${valor}`,
  pontoNota: (decimal: string, milhar: string) => `O ponto pode separar decimais ou milhares: ${decimal} ou ${milhar}.`,
  /** Na lista dos valores lidos sem dúvida, o valor cuja mudança voltou com falha. */
  naoGuardado: 'não guardado',
  naoGuardadosNaPagina: (nomes: readonly string[]) =>
    nomes.length === 1 ? `Não foi guardado: ${nomes[0]}.` : `Não foram guardados: ${nomes.slice(0, -1).join(', ')} e ${nomes[nomes.length - 1]}.`,
  escreverDeNovo: 'Escrever de novo',
  sera: 'Será guardado como',
  seraFim: (nome: string) => `, a unidade de ${nome} em Exames.`,
  naoNumero: 'Escreva só o número, como está no laudo.',
  falhaRede: (valor: string) =>
    `A conexão caiu no caminho. O ${valor} continua no campo: tente de novo, repetir não cria valor duplicado.`,
  falhaTitulo: 'Não deu para saber se foi guardado.',
  maisDepois: (n: number) => `E mais ${n} depois deste, na ordem do laudo.`,
  confirmar: 'Confirmar laudo',
  confirmando: 'Confirmando',
  nota: 'Ao confirmar, os valores vão para Exames e o laudo fica como conferido na linha do tempo.',
  notaPaginaInteira: 'Cada decisão fica guardada na hora: dá para sair e continuar depois.',
  aceitos: (pagina: number | null, n: number) =>
    `${pagina === null ? '' : `Página ${pagina}: `}${plural(n, 'valor lido', 'valores lidos')} sem dúvida`,
  aceitosTelefone: (n: number) => `${plural(n, 'valor lido', 'valores lidos')} sem dúvida`,
  aceitosIntro: 'Na ordem do laudo, como o leitor leu. Se algum não bate com o papel, clique nele.',
  aceitosIntroTelefone: 'Na ordem do laudo, como o leitor leu. Se algum não bate com o papel, toque nele.',
  entramComoLeu: 'Entram como o leitor leu.',
  mudarValor: (nome: string) => `Mudar ${nome}`,
  nenhumTitulo: 'Nenhum valor em dúvida',
  nenhumApoio: (n: number) => `O leitor leu ${plural(n, 'valor', 'valores')} sem dúvida. Confirme o laudo para eles entrarem em Exames.`,
  faltaConfirmarTitulo: 'Falta confirmar o laudo',
  faltaConfirmarApoio: 'Antes, dá para conferir os valores lidos sem dúvida.',
  notaAoConfirmar: (emExames: number, semGrafico: readonly string[]) =>
    `Ao confirmar, ${plural(emExames, 'valor vai', 'valores vão')} para Exames${
      semGrafico.length === 1 ? `, e ${semGrafico[0]} fica guardado sem gráfico` : semGrafico.length > 1 ? `, e ${semGrafico.length} ficam guardados sem gráfico` : ''
    }. Depois, as decisões não mudam mais.`,
  nomeNaoReconhecido: 'Nome não reconhecido',
  emDuvidaNaFila: 'Valor em dúvida',
  naoEExameNaLista: 'não é exame',
  falhaSemValor: 'A conexão caiu no caminho. Tente de novo: repetir não cria valor duplicado.',
  /** A nova busca do laudo falhou com a conferência aberta: a tela continua, e diz. */
  buscaTitulo: 'Não deu para atualizar o laudo.',
  buscaTexto: 'O que você fez nesta tela continua aqui. Confira a internet e busque de novo.',
  buscarDeNovo: 'Buscar de novo',
  buscando: 'Buscando',
} as const

export const NOME = {
  titulo: (crianca: string) => `Este laudo é de ${crianca}?`,
  apoio: 'O nome impresso não é igual ao do cadastro. Confira antes dos valores.',
  etapa: 'Confira o nome no laudo',
  continuar: (crianca: string) => `É de ${crianca}, continuar`,
  descartar: 'Descartar este laudo',
  ajudaDescartar: (crianca: string) => `Descartar tira o laudo da linha do tempo de ${crianca}, e nenhum valor dele vai para Exames.`,
  descartarTitulo: 'Descartar este laudo?',
  descartarTexto: (crianca: string, paginas: number) =>
    `Ele sai da linha do tempo de ${crianca}, com ${paginas === 1 ? 'a página' : `as ${paginas} páginas`}, e nenhum valor dele vai para Exames. Para ter o laudo de volta, é preciso enviá-lo de novo.`,
  descartarSim: 'Descartar o laudo',
  descartarNao: 'Não descartar',
  descartando: 'Descartando',
  /** O back não tem a rota de descartar (404 ou 405): a frase fica no lugar, e o laudo continua como estava. */
  naoDescartaTitulo: 'Este laudo não pode ser descartado por aqui.',
  naoDescartaTexto: (crianca: string) =>
    `Ele continua na linha do tempo de ${crianca}, e nenhum valor dele vai para Exames enquanto não for confirmado.`,
  textoAntes: 'O nome lido neste laudo não é igual ao do cadastro,',
  textoDepois: 'No papel, ele fica no alto, em "Paciente".',
} as const

/** "Os 2 valores estão decididos." ou, sem nenhum em dúvida, "O leitor leu os 14 valores sem dúvida." */
function valoresDecididos(n: number, lidos: number): string {
  if (n === 0) return `O leitor leu ${lidos === 1 ? 'o valor' : `os ${lidos} valores`} sem dúvida.`
  return n === 1 ? 'O valor em dúvida está decidido.' : `Os ${n} valores estão decididos.`
}

export const DATA = {
  titulo: 'Data da coleta',
  faltaTitulo: 'Falta a data da coleta',
  faltaApoio: (n: number, lidos: number) =>
    `${valoresDecididos(n, lidos)} Sem a data, o laudo não pode ser confirmado.`,
  duvidaTitulo: 'Confira a data da coleta',
  duvidaApoio: (n: number, lidos: number) => `${valoresDecididos(n, lidos)} Falta a data, que ficou em dúvida.`,
  rotulo: 'Data que está no laudo',
  liberacao: 'Liberação impressa no laudo',
  ajuda: (paginas: number) => `Só os números: o campo põe as barras.${paginas > 1 ? ` A data vale para as ${paginas} páginas.` : ''}`,
  ajudaLida: 'O campo veio com a data que o leitor leu. Só os números: o campo põe as barras.',
  decidida: (data: string) => `Data da coleta: ${data}.`,
  vale: (paginas: number) => (paginas > 1 ? `Vale para as ${paginas} páginas.` : 'Vale para o laudo.'),
  futura: 'A data vai até hoje. Confira o ano.',
  errada: 'Confira a data: dia, mês e ano.',
  naFilaDuvida: 'Em dúvida',
  naFilaInformar: 'A informar',
} as const

/** Por que o leitor deixou a data da coleta em dúvida, nas palavras da leitura. */
export function motivoDaData(motivos: readonly string[]): string {
  if (motivos.includes('sem_data_de_coleta')) return 'O leitor não achou a data da coleta neste laudo. Confira no papel.'
  if (motivos.includes('coleta_depois_da_liberacao')) return 'A data lida fica depois da data de liberação. Confira no laudo.'
  if (motivos.includes('data_diferente_entre_paginas')) return 'As páginas trazem datas diferentes. Confira no laudo.'
  if (motivos.includes('coleta_longe_da_liberacao')) return 'A data lida fica longe da data de liberação. Confira no laudo.'
  return 'O leitor não tem certeza da data da coleta. Confira no laudo.'
}

/**
 * Por que o leitor deixou o valor em dúvida, nas palavras da leitura (nunca da saúde). `daVez`: o texto inteiro,
 * no item aberto; sem isso, a frase curta da linha recolhida.
 */
export function motivoDoItem(motivos: readonly string[], paginaInteira: boolean, daVez = true): string {
  if (motivos.includes('nome_nao_reconhecido')) {
    return daVez
      ? 'O leitor não reconheceu o nome deste exame. O valor fica guardado no laudo e não entra nos gráficos de exame.'
      : 'Nome não reconhecido. O valor fica guardado no laudo e não entra nos gráficos de exame.'
  }
  if (paginaInteira) {
    return motivos.includes('fora_da_faixa_plausivel')
      ? 'O leitor não tem certeza desta página nem deste número. Confira no papel.'
      : 'A página inteira ficou em dúvida. Confira este valor no papel.'
  }
  if (motivos.includes('unidade_incompativel') || motivos.includes('sem_unidade_para_converter')) {
    return 'O leitor não tem certeza da unidade deste valor. Confira no laudo.'
  }
  if (motivos.includes('valor_nao_numerico') || motivos.includes('valor_com_sinal')) return 'O leitor não conseguiu ler este número. Confira no laudo.'
  if (motivos.includes('nome_ambiguo')) return 'O nome deste exame pode ser de mais de um exame. Confira no laudo.'
  return 'O leitor não tem certeza deste número. Confira no laudo.'
}

/** O laudo descartado: a frase no lugar da conferência, sem aviso solto. */
export const DESCARTADO = {
  titulo: 'Laudo descartado',
  apoio: (crianca: string) => `Ele saiu da linha do tempo de ${crianca}, e nenhum valor dele foi para Exames.`,
  frase: 'Laudo descartado.',
  arquivo: (telefone: boolean) => `O arquivo no seu ${telefone ? 'telefone' : 'computador'} continua com você.`,
} as const

export const CONFERIDO = {
  titulo: 'Laudo conferido',
  semDuvidaTitulo: 'Nenhum valor em dúvida',
  semDuvidaApoio: (n: number) => `O leitor leu os ${n} valores sem dúvida. Eles já estão em Exames, sem você precisar confirmar.`,
  semDuvidaApoioTelefone: (n: number) => `Os ${n} valores já estão em Exames, como o leitor leu.`,
  semDuvidaNota: 'O laudo já está na linha do tempo, como conferido. Um exame com uma coleta só aparece em Exames sem gráfico; o gráfico surge quando chega a segunda.',
  nota: 'Um valor com uma coleta só aparece em Exames sem gráfico; o gráfico surge quando chega a segunda.',
  verEmExames: 'Ver em Exames',
  verLinha: 'Ver na linha do tempo',
  emExames: (n: number) => `${plural(n, 'valor conferido está', 'valores conferidos estão')} em Exames.`,
  semGrafico: (nomes: readonly string[]) =>
    nomes.length === 1
      ? `1 ficou guardado sem gráfico, o ${nomes[0]?.replace(/ /g, ' ')}.`
      : `${nomes.length} ficaram guardados sem gráfico: ${nomes.slice(0, -1).join(', ')} e ${nomes[nomes.length - 1]}.`,
  paginasConfirmadas: (n: number) => (n === 1 ? 'A página está confirmada.' : `As ${n} páginas estão confirmadas.`),
  voceMudou: (n: number) => (n === 0 ? 'Você não mudou nenhum valor.' : `Você mudou ${plural(n, 'valor', 'valores')}.`),
  conferidoPorMedico: (nome: string | null) => `Conferido pela família e por ${nome ?? 'um profissional de saúde'}.`,
  enviadoPorVoceSemMedico: 'Enviado por você, ainda sem conferência do médico.',
  semMedico: 'Ainda sem conferência do médico.',
  enviadoPorVoce: (dia: string) => `Enviado ${dia} por você.`,
  enviadoEConferido: 'Enviado e conferido por você.',
  coletaEm: (data: string) => `Coleta em ${data}.`,
  porVoce: 'por você',
  pelaFamilia: 'pela família',
  por: (nome: string) => `por ${nome}`,
  depoisDaFamilia: (dia: string) => `${dia}, por você, depois da família.`,
  lidosNasPaginas: (valores: number, paginas: number) =>
    `${plural(valores, 'valor lido', 'valores lidos')} ${paginas === 1 ? 'na página' : `nas ${paginas} páginas`}.`,
  emaisN: (n: number) => ` e mais ${n}`,
  buscando: 'Buscando os valores do laudo',
} as const

export const FAMILIA = {
  titulo: 'Laudo enviado pela família',
  apoio: 'A família já conferiu.',
  apoioSemMedico: 'A família já conferiu. Ainda sem conferência do médico.',
  conferidoEm: (data: string) => `Conferido pela família ${data}.`,
  conferirTambem: 'Conferir também',
  conferindo: 'Conferindo',
  conferirTambemTexto: 'Confirma que você também conferiu este laudo. O que você mudar antes fica com o seu nome.',
  familiaCorrigiu: (lido: string) => `A família corrigiu: o leitor tinha lido ${lido}.`,
  voceMudou: (lido: string) => `Você mudou: o leitor tinha lido ${lido}.`,
} as const
