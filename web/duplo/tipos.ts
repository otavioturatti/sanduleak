// O "banco" do duplo: as tabelas do back que as rotas do front tocam, em memória.
// Os nomes seguem o português do contrato; o comentário de cada tipo diz de que tabela do back ele saiu.
import type { Decisao as CodigoDaDecisao, Nivel, Origem, StatusNoBack, TipoDeConta } from '../contrato/codigos.ts'

/** identity.users mais o selo (identity.verifications). */
export interface Usuario {
  id: string
  tipo: TipoDeConta
  /** display_name: nulo para quem entrou pelo link (responsável). */
  nome: string | null
  email: string
  celular: string
  criadoEm: number
  selo: { conselho: string; validoAte: number } | null
}

/** children.children */
export interface Crianca {
  id: string
  nome: string
  nascimento: string
  criadaPor: string
  criadaEm: number
}

/** children.guardians */
export interface Responsavel {
  criancaId: string
  usuarioId: string
  prova: 'pendente' | 'aprovado' | 'recusado'
  removidoEm: number | null
  criadoEm: number
}

/** access.grants */
export interface Concessao {
  id: string
  criancaId: string
  usuarioId: string
  nivel: Nivel
  tipo: 'convite' | 'visita'
  concedidaEm: number
  revogadaEm: number | null
  venceEm: number | null
}

/** children.about_versions */
export interface VersaoDoSobre {
  id: string
  criancaId: string
  conteudo: string
  autor: string
  criadoEm: number
}

/** identity.sessions (a chave é o hash do cookie). */
export interface Sessao {
  hash: string
  usuarioId: string
  aparelho: string
  criadaEm: number
  venceEm: number
  revogadaEm: number | null
  /** strong_auth_at: confirmação do código do dia. */
  confirmacaoForteEm: number | null
  /** shared_device (desde d4f1cdb): aberta com `dispositivoCompartilhado`, dura 4 horas. Gravada, nunca lida. */
  compartilhada: boolean
}

/** identity.devices */
export interface Aparelho {
  usuarioId: string
  aparelho: string
  confiavelEm: number | null
}

/** identity.login_tokens (a chave é o hash do token). */
export interface TokenDeEntrada {
  hash: string
  email: string
  celular: string
  criadoEm: number
  venceEm: number
  usadoEm: number | null
}

/** identity.device_codes */
export interface CodigoDeAparelho {
  tokenHash: string
  aparelho: string
  codigoHash: string
  venceEm: number
  tentativas: number
  usadoEm: number | null
  criadoEm: number
}

/** identity.step_up_codes (a chave é o hash da sessão). */
export interface CodigoDoDia {
  sessaoHash: string
  codigoHash: string
  venceEm: number
  tentativas: number
}

/** documents.headers */
export interface Cabecalho {
  laboratorio: string | null
  paciente: string | null
  dataColeta: string | null
  situacao: string | null
  motivos: string[]
  dataLiberacao: string | null
}

/** documents.documents */
export interface Documento {
  id: string
  criancaId: string
  enviadoPor: string
  /** source: família ou profissional, pelo perfil de quem enviou. */
  origem: Exclude<Origem, 'escola'>
  /** Inclui "descartado" (desde d4f1cdb), que nunca sai numa resposta: o documento passa a dar 404. */
  status: StatusNoBack
  recusa: string | null
  protocolo: string
  estadoDoModulo: string
  totalDePaginas: number | null
  versoes: Readonly<Record<string, string>> | null
  /** Qual cenário do motor simulado este documento segue. */
  cenario: string
  /** Código de recusa pedido em /__duplo/proximo-envio (vale só no cenário "recusado"). */
  recusaPedida: string | null
  enviadoEm: number
  atualizadoEm: number
  cabecalho: Cabecalho | null
  /** Data da coleta gravada nos resultados quando a primeira página foi confirmada. */
  dataColetaConfirmada: string | null
  /** Nome do paciente impresso, quando o laudo do cenário é de outra criança fictícia (o acervo é todo do Benício). */
  pacienteImpresso: string | null
}

/** documents.validations: o profissional nível tudo que conferiu também o laudo da família (D17). */
export interface Validacao {
  documentoId: string
  usuarioId: string
  em: number
}

/** documents.pages */
export interface PaginaGravada {
  documentoId: string
  numero: number
  estado: string
  confirmadaEm: number | null
  confirmadaPor: string | null
}

export interface Impresso {
  exame: string | null
  valor: string | null
  unidade: string | null
  referencia: string | null
}

/** exams.readings */
export interface LeituraGravada {
  id: string
  documentoId: string
  pagina: number
  ordem: number
  impresso: Impresso
  exameId: string | null
  valor: number | null
  unidade: string | null
  valorPadrao: number | null
  unidadePadrao: string | null
  situacao: 'aceitar' | 'confirmar'
  motivos: string[]
  criadaEm: number
}

/** exams.decisions (uma por leitura; vale a última). */
export interface DecisaoGravada {
  leituraId: string
  decisao: CodigoDaDecisao
  valorCorrigido: number | null
  /** corrected_unit (desde d4f1cdb): a unidade em que o valor corrigido foi informado. Nula fora de "corrigido". */
  unidadeCorrigida: string | null
  decididaPor: string
  decididaEm: number
}

/** exams.results (só inserção). */
export interface Resultado {
  id: string
  criancaId: string
  exameId: string
  valor: number
  unidade: string | null
  referencia: string | null
  dataColeta: string
  laboratorio: string | null
  documentoId: string
  leituraId: string
  confirmadoPor: string
  confirmadoEm: number
  /**
   * LACUNA (proposta nossa): o resultado que tomou o lugar deste, quando a médica muda um valor que a família conferiu.
   * A tabela é só de inserção: a correção vira um resultado novo, ligado ao anterior, e o anterior sai da curva.
   */
  substituidoPor?: string
}

/** timeline.entries */
export interface Entrada {
  id: string
  criancaId: string
  tipo: 'exame' | 'documento' | 'manual'
  documentoId: string
  autor: string
  criadaEm: number
  dataInformada: string | null
  tipoInformado: string | null
}

/** alerts.alerts */
export interface Alerta {
  id: string
  criancaId: string
  autor: string
  origem: Origem
  texto: string
  criadoEm: number
  encerradoEm: number | null
}

/** alerts.recipients */
export interface Destinatario {
  alertaId: string
  usuarioId: string
  criancaId: string
  autor: string
  cienteEm: number | null
}

/** school.observations */
export interface Observacao {
  id: string
  criancaId: string
  autor: string
  tema: string
  texto: string
  criadaEm: number
}

/** Um aviso gravado na caixa de saída (mesmo formato do FileNotificationSender). */
export interface Aviso {
  arquivo: string
  canal: 'email' | 'sms'
  para: string
  texto: string
  criadoEm: number
}

export interface Estado {
  nome: string
  usuarios: Usuario[]
  criancas: Crianca[]
  responsaveis: Responsavel[]
  concessoes: Concessao[]
  sobre: VersaoDoSobre[]
  sessoes: Map<string, Sessao>
  aparelhos: Aparelho[]
  tokens: Map<string, TokenDeEntrada>
  codigosDeAparelho: CodigoDeAparelho[]
  codigosDoDia: Map<string, CodigoDoDia>
  documentos: Documento[]
  validacoes: Validacao[]
  paginas: PaginaGravada[]
  leituras: LeituraGravada[]
  decisoes: Map<string, DecisaoGravada>
  resultados: Resultado[]
  entradas: Entrada[]
  alertas: Alerta[]
  destinatarios: Destinatario[]
  observacoes: Observacao[]
  avisos: Aviso[]
}

export function estadoVazio(nome: string): Estado {
  return {
    nome,
    usuarios: [],
    criancas: [],
    responsaveis: [],
    concessoes: [],
    sobre: [],
    sessoes: new Map(),
    aparelhos: [],
    tokens: new Map(),
    codigosDeAparelho: [],
    codigosDoDia: new Map(),
    documentos: [],
    validacoes: [],
    paginas: [],
    leituras: [],
    decisoes: new Map(),
    resultados: [],
    entradas: [],
    alertas: [],
    destinatarios: [],
    observacoes: [],
    avisos: [],
  }
}
