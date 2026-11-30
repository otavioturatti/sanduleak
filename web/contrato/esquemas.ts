// Esquemas das respostas do back. É a fonte única dos tipos do front: nenhum tipo de resposta é escrito à mão.
// Cada esquema cita o arquivo do back de onde saiu (origin/kristina em d4f1cdb, o mesmo backend/ da dev em 76ea066,
// pasta backend/src/Sanduleak.Core/Modules). Conferido campo a campo em 29/11/2026.
// JSON do back: campos em camelCase, Guid como texto, DateOnly como "AAAA-MM-DD", DateTimeOffset em ISO 8601,
// decimal como número.
//
// Campos marcados como LACUNA ainda não existem no back. Entram como opcionais para a tela funcionar
// antes e depois do pull request que os cria (ver src/api/adaptadores). O comentário de cada um diz de onde veio o
// nome: "branch de correções" é origin/arthur-correcoes-back (38faaf8); "proposta nossa" é nome que o front escolheu
// e que muda quando o Kristen aplicar os pedidos de 28/11/2026 (o servidor falso e o adaptador mudam juntos).
//
// Campos marcados "desde d4f1cdb" já vêm do back com este nome. Continuam opcionais só para o front aceitar a
// resposta de um back mais velho; o de referência sempre manda. O comentário diz quando o back calcula diferente do
// que a tela precisa (o adaptador corrige).
import * as v from 'valibot'
import {
  DECISAO,
  ESTADO_DA_PAGINA,
  FORMATO,
  NIVEL,
  ORIGEM,
  PERFIL,
  SITUACAO_DA_LEITURA,
  STATUS_DO_DOCUMENTO,
  STATUS_DO_REGISTRO,
  TIPO_DE_CONTA,
  TIPO_DO_REGISTRO,
  VINCULO,
} from './codigos.ts'

const Uuid = v.pipe(v.string(), v.uuid())
/** Instante em ISO 8601, como o back serializa DateTimeOffset. */
const Instante = v.pipe(v.string(), v.isoTimestamp())
/** Dia no formato AAAA-MM-DD. */
const Dia = v.pipe(v.string(), v.regex(FORMATO.dia))
const Inteiro = v.pipe(v.number(), v.integer())
/** Imagem pequena embutida no JSON, para não custar uma leitura registrada por miniatura. */
const ImagemEmbutida = v.pipe(v.string(), v.startsWith('data:image/'))
const LadoDoDocumento = v.picklist(['familia', 'profissional'])

/**
 * LACUNA (proposta nossa): uma conferência do laudo. A de quem enviou sai da confirmação das páginas
 * (documents.pages.confirmed_by); a do profissional que conferiu também, de documents.validations.
 */
export const ConferenciaFeita = v.object({ userId: Uuid, origem: LadoDoDocumento, em: Instante })
export type ConferenciaFeita = v.InferOutput<typeof ConferenciaFeita>

function pagina<T extends v.GenericSchema>(item: T) {
  return v.object({ items: v.array(item), nextCursor: v.nullable(v.string()) })
}

// ---------------------------------------------------------------------------------------------
// Erros (Shared/Problems.cs). O código é o último pedaço de `type` quando o erro é do próprio back.
// ---------------------------------------------------------------------------------------------

export const Problema = v.object({
  type: v.optional(v.string()),
  title: v.optional(v.string()),
  status: v.optional(Inteiro),
})
export type Problema = v.InferOutput<typeof Problema>

// ---------------------------------------------------------------------------------------------
// Entrada (Identity)
// ---------------------------------------------------------------------------------------------

/** POST /auth/link/confirm, 202: aparelho novo, o código foi por SMS. Com 204 a sessão já abriu. */
export const PrecisaCodigo = v.object({ precisaCodigo: v.literal(true), canal: v.string() })
export type PrecisaCodigo = v.InferOutput<typeof PrecisaCodigo>

/** GET /me (Identity/QuemSouEu/QuemSouEu.cs, desde d4f1cdb). Só a própria sessão: sem e-mail e sem celular. */
export const Eu = v.object({
  userId: Uuid,
  tipoDeConta: v.picklist(TIPO_DE_CONTA),
  nome: v.nullable(v.string()),
  verificado: v.boolean(),
})
export type Eu = v.InferOutput<typeof Eu>

// ---------------------------------------------------------------------------------------------
// Crianças (Children)
// ---------------------------------------------------------------------------------------------

/** GET /me/children (Children/MinhasCriancas/MinhasCriancas.cs). Perfil nulo: o vínculo ainda espera o time. */
export const Crianca = v.object({
  childId: Uuid,
  nome: v.string(),
  perfil: v.nullable(v.picklist(PERFIL)),
  nivel: v.nullable(v.picklist(NIVEL)),
  vinculo: v.nullable(v.picklist(VINCULO)),
  /** Desde d4f1cdb (MinhasCriancas.cs:9,56): nascimento, AAAA-MM-DD, para todo perfil (inclusive escola). */
  dataNascimento: v.optional(v.nullable(Dia)),
  /** LACUNA (proposta nossa): laudos que esperam a conferência de quem pede (conferir, ou conferir também). */
  laudosAConferir: v.optional(Inteiro),
})
export type Crianca = v.InferOutput<typeof Crianca>

export const MinhasCriancas = pagina(Crianca)
export type MinhasCriancas = v.InferOutput<typeof MinhasCriancas>

/** POST /children, 201 (Children/CriarHistorico/CriarHistorico.cs). */
export const CriancaCriada = v.object({ childId: Uuid, vinculo: v.literal('pendente') })
export type CriancaCriada = v.InferOutput<typeof CriancaCriada>

/**
 * GET /children/{id}/about (Children/SobreACrianca/SobreACrianca.cs).
 * Sem versão nenhuma o back devolve só { conteudo: null }.
 */
export const SobreACrianca = v.object({
  versaoId: v.optional(Uuid),
  conteudo: v.nullable(v.string()),
  autor: v.optional(Uuid),
  criadoEm: v.optional(Instante),
})
export type SobreACrianca = v.InferOutput<typeof SobreACrianca>

/** POST /children/{id}/about, 201. */
export const SobreGravado = v.object({ versaoId: Uuid })
export type SobreGravado = v.InferOutput<typeof SobreGravado>

/** LACUNA: GET /children/{id}/people. Nome vem nulo para responsável e visitante. */
export const Pessoa = v.object({
  userId: Uuid,
  nome: v.nullable(v.string()),
  tipoDeConta: v.picklist(TIPO_DE_CONTA),
  papel: v.picklist(['responsavel', 'profissional', 'escola', 'visitante']),
  /** Só a família recebe o nível dos outros. */
  nivel: v.nullable(v.picklist(NIVEL)),
  /** Conselho do selo (por exemplo "CRM"). É o que existe no lugar de profissão. */
  conselho: v.nullable(v.string()),
  verificado: v.boolean(),
  /** Falso: teve acesso e não tem mais. */
  ativo: v.boolean(),
  eu: v.boolean(),
})
export type Pessoa = v.InferOutput<typeof Pessoa>

export const Pessoas = v.object({ items: v.array(Pessoa) })
export type Pessoas = v.InferOutput<typeof Pessoas>

// ---------------------------------------------------------------------------------------------
// Documentos (Documents)
// ---------------------------------------------------------------------------------------------

/** POST /children/{id}/documents, 202 (Documents/Enviar/EnviarDocumento.cs). */
export const DocumentoEnviado = v.object({ documentId: Uuid, status: v.literal('recebido') })
export type DocumentoEnviado = v.InferOutput<typeof DocumentoEnviado>

export const PaginaDoDocumento = v.object({
  numero: Inteiro,
  estado: v.picklist(ESTADO_DA_PAGINA),
  confirmada: v.boolean(),
})
export type PaginaDoDocumento = v.InferOutput<typeof PaginaDoDocumento>

export const Cabecalho = v.object({
  laboratorio: v.nullable(v.string()),
  dataColeta: v.nullable(Dia),
  situacaoDataColeta: v.nullable(v.string()),
  dataLiberacao: v.nullable(Dia),
})
export type Cabecalho = v.InferOutput<typeof Cabecalho>

/**
 * GET /documents/{id} (Documents/Consultar/ConsultarDocumento.cs). Documento descartado: 404, como se não existisse.
 *
 * As bandeiras desde d4f1cdb (ConsultarDocumento.cs:82-91) dizem o que quem olha poderia fazer pela matriz, sem olhar
 * o estado do documento: `podeConferir` vem verdadeiro em laudo já conferido ou ainda em leitura, `podeBaixar` em
 * recusado e `podeDescartar` em conferido. E `podeAbrir` vem falso para o profissional nível tudo no laudo da família,
 * embora a página seja servida (PaginaDoDocumento.cs:63-64). O adaptador cruza cada uma com o estado.
 */
export const Documento = v.object({
  documentId: Uuid,
  status: v.picklist(STATUS_DO_DOCUMENTO),
  /** Código da recusa. O motor pode ganhar recusas novas, por isso é texto e não lista fechada. */
  recusa: v.nullable(v.string()),
  totalDePaginas: v.nullable(Inteiro),
  paginas: v.array(PaginaDoDocumento),
  cabecalho: v.nullable(Cabecalho),
  enviadoEm: Instante,
  /** Desde d4f1cdb: de que lado veio o documento (documents.source). Serve ao aviso "enviado pela família". */
  origem: v.optional(v.picklist(ORIGEM)),
  /** Desde d4f1cdb: quem olha enviou o documento, ou validou o da família (ConfirmationPolicy.CanConfirm). */
  podeConferir: v.optional(v.boolean()),
  /** Desde d4f1cdb: quem olha pode ver a cópia limpa. */
  podeAbrir: v.optional(v.boolean()),
  /** Desde d4f1cdb: quem olha pode baixar (ainda pede o código do dia). */
  podeBaixar: v.optional(v.boolean()),
  /** Desde d4f1cdb: quem olha pode descartar (DescartarDocumento: a família, qualquer um; os outros, o que enviaram). */
  podeDescartar: v.optional(v.boolean()),
  /** Desde d4f1cdb: quem pede é quem enviou. Não revela o autor de laudo alheio aguardando (D16). */
  enviadoPorVoce: v.optional(v.boolean()),
  /** LACUNA (proposta nossa): quem pede é profissional nível tudo e pode "Conferir também" este laudo da família. */
  podeConferirTambem: v.optional(v.boolean()),
  /** LACUNA (proposta nossa): quem já conferiu, na ordem. Sem ela não se sabe se um profissional conferiu. */
  conferencias: v.optional(v.array(ConferenciaFeita)),
  /**
   * LACUNA (proposta nossa, achado I8): a criança do documento. Os dois backs vivos resolvem a criança pelo documento
   * e não dizem qual é: o laudo de uma criança abre no endereço de outra.
   */
  childId: v.optional(Uuid),
  /**
   * LACUNA (proposta nossa, achado I10): quem olha pode mudar um valor do laudo que a família conferiu (decisão do
   * Arthur de 28/11/2026, antes de "Conferir também"). Nos dois backs vivos a médica leva 404 antes de validar e 409
   * depois (DecidirLeitura.cs:46,55): sem o campo, não pode.
   */
  podeMudarDepoisDaFamilia: v.optional(v.boolean()),
})
export type Documento = v.InferOutput<typeof Documento>

/** POST /documents/{id}/manual, 201 (Documents/Manual/RegistrarManual.cs). */
export const ManualRegistrado = v.object({ documentId: Uuid })
export type ManualRegistrado = v.InferOutput<typeof ManualRegistrado>

// ---------------------------------------------------------------------------------------------
// Leituras, decisão e confirmação (Exams)
// ---------------------------------------------------------------------------------------------

/** O que estava impresso no laudo. É texto do laudo: a tela escapa e limita o tamanho. */
export const Impresso = v.object({
  exame: v.nullable(v.string()),
  valor: v.nullable(v.string()),
  unidade: v.nullable(v.string()),
  referencia: v.nullable(v.string()),
})
export type Impresso = v.InferOutput<typeof Impresso>

/**
 * Um item lido (Exams/Leituras/LeiturasDoDocumento.cs).
 * Regras do back em Exams/Decidir/DecidirLeitura.cs que a tela espelha:
 * "certo" exige exameId e valorPadrao; "corrigido" exige exameId, o valor e `unidadeCorrigida` igual à unidade padrão
 * do exame no catálogo (o back não converte); item sem exameId só aceita "nao_e_exame".
 * `unidadePadrao` é o `std_unit` cru (LeiturasDoDocumento.cs:114): vem nulo justamente no item que o leitor não
 * converteu (R4-1, ainda aberto em d4f1cdb). O adaptador busca então a unidade do catálogo na série do exame.
 */
export const Leitura = v.object({
  readingId: Uuid,
  ordem: Inteiro,
  impresso: Impresso,
  exameId: v.nullable(v.string()),
  exameNome: v.nullable(v.string()),
  valor: v.nullable(v.number()),
  unidade: v.nullable(v.string()),
  valorPadrao: v.nullable(v.number()),
  unidadePadrao: v.nullable(v.string()),
  situacao: v.picklist(SITUACAO_DA_LEITURA),
  /** Códigos de motivo. Lista aberta: motivo desconhecido cai no texto genérico. */
  motivos: v.array(v.string()),
  decisao: v.nullable(v.picklist(DECISAO)),
  valorCorrigido: v.nullable(v.number()),
  /**
   * LACUNA (proposta nossa): quanto multiplica o número impresso, na unidade impressa, para chegar à unidadePadrao
   * (1 quando são a mesma). Nulo: conversão desconhecida. O back de d4f1cdb não converte nem manda fator: exige o
   * valor já na unidade padrão, com `unidadeCorrigida` (DecidirLeitura.cs:71-73). Na branch de correções (R4-1) a
   * unidadePadrao já vem também no item em "confirmar"; o fator é o pedido seguinte, para a pessoa digitar como está
   * no papel.
   */
  fatorDoPapel: v.optional(v.nullable(v.number())),
  /** LACUNA (proposta nossa; mesmo nome de Exame e Serie): casas decimais do catálogo para o exame do item. */
  casasDecimais: v.optional(v.nullable(Inteiro)),
  /**
   * LACUNA (proposta nossa): quem guardou a decisão do item. Decisão do Arthur de 28/11/2026: a médica nível tudo
   * pode mudar um valor do laudo que a família conferiu, antes do "Conferir também", e o valor mudado fica com o nome
   * dela. Nulo: sem decisão.
   */
  decididaPor: v.optional(v.nullable(Uuid)),
})
export type Leitura = v.InferOutput<typeof Leitura>

export const PaginaDeLeituras = v.object({
  numero: Inteiro,
  estado: v.picklist(ESTADO_DA_PAGINA),
  confirmada: v.boolean(),
  itens: v.array(Leitura),
})
export type PaginaDeLeituras = v.InferOutput<typeof PaginaDeLeituras>

export const DataDaColeta = v.object({
  valor: v.nullable(Dia),
  situacao: v.nullable(v.string()),
  motivos: v.array(v.string()),
})
export type DataDaColeta = v.InferOutput<typeof DataDaColeta>

/** GET /documents/{id}/readings. nomeConfere falso: o nome impresso não bate com o cadastro (só aviso). */
export const Leituras = v.object({
  nomeConfere: v.nullable(v.boolean()),
  dataColeta: v.nullable(DataDaColeta),
  paginas: v.array(PaginaDeLeituras),
})
export type Leituras = v.InferOutput<typeof Leituras>

/**
 * POST /documents/{id}/pages/{n}/confirm, 201 (Exams/ConfirmarPagina/ConfirmarPagina.cs).
 * LACUNA: o mesmo corpo em POST /documents/{id}/confirm, a confirmação do laudo inteiro (proposta nossa).
 */
export const PaginaConfirmada = v.object({ resultados: Inteiro })
export type PaginaConfirmada = v.InferOutput<typeof PaginaConfirmada>

// ---------------------------------------------------------------------------------------------
// Exames e curva (Exams). O back nunca interpreta valor, e a tela também não.
// ---------------------------------------------------------------------------------------------

/** Item de GET /children/{id}/exams (Exams/Exames/ExamesDaCrianca.cs). `grupo` é identificador, não rótulo. */
export const Exame = v.object({
  exameId: v.string(),
  nome: v.nullable(v.string()),
  grupo: v.nullable(v.string()),
  unidade: v.nullable(v.string()),
  ultimo: v.object({ valor: v.number(), dataColeta: Dia }),
  /** Desde d4f1cdb (ExamesDaCrianca.cs:12-14): número de coletas confirmadas deste exame. */
  coletas: v.optional(Inteiro),
  /** Desde d4f1cdb: casas decimais do catálogo, para mostrar o valor como o laudo imprime. */
  casasDecimais: v.optional(v.nullable(Inteiro)),
  /** Desde d4f1cdb: os pontos do gráfico pequeno, em ordem de coleta, para não pedir uma série por exame. */
  pontos: v.optional(v.array(v.object({ dataColeta: Dia, valor: v.number() }))),
})
export type Exame = v.InferOutput<typeof Exame>

export const Exames = v.object({ items: v.array(Exame) })
export type Exames = v.InferOutput<typeof Exames>

/**
 * Um ponto da curva. `referencia` é o texto impresso naquele laudo, mostrado como está.
 * O valor nunca vem nulo nos backs de hoje (exams.results.value é `not null`, SerieDoExame.cs:115), mas o esquema
 * tolera: um ponto sem valor não pode derrubar a série inteira. O adaptador deixa esse ponto fora do gráfico.
 */
export const Ponto = v.object({
  dataColeta: Dia,
  valor: v.nullable(v.number()),
  laboratorio: v.nullable(v.string()),
  referencia: v.nullable(v.string()),
  documentId: Uuid,
  /** Desde d4f1cdb (SerieDoExame.cs:8,29): quem enviou o laudo do ponto (documents.uploaded_by). */
  enviadoPor: v.optional(Uuid),
  /** LACUNA (proposta nossa): de que lado veio o laudo do ponto. */
  origem: v.optional(LadoDoDocumento),
  /** LACUNA (proposta nossa; mesmos nomes do Documento): o que quem pede pode fazer com o laudo deste ponto. */
  podeAbrir: v.optional(v.boolean()),
  podeBaixar: v.optional(v.boolean()),
  conferencias: v.optional(v.array(ConferenciaFeita)),
})
export type Ponto = v.InferOutput<typeof Ponto>

/**
 * GET /children/{id}/exams/{code}/series (Exams/Serie/SerieDoExame.cs). Responde 200 para todo código de até 64
 * caracteres, mesmo sem ponto: `unidade` é a unidade padrão do catálogo atual, a mesma que a decisão "corrigido" exige.
 */
export const Serie = v.object({
  exameId: v.string(),
  nome: v.nullable(v.string()),
  unidade: v.nullable(v.string()),
  casasDecimais: v.nullable(Inteiro),
  pontos: v.array(Ponto),
})
export type Serie = v.InferOutput<typeof Serie>

/**
 * GET /children/{id}/exams/series?codes=a,b (Exams/Serie/SerieDoExame.cs, SeriesDoExame, desde d4f1cdb): várias
 * séries numa leitura só, em ordem de código. Só vêm os exames que têm ponto; sem `codes`, todos.
 */
export const Series = v.object({ series: v.array(Serie) })
export type Series = v.InferOutput<typeof Series>

// ---------------------------------------------------------------------------------------------
// Linha do tempo (Timeline)
// ---------------------------------------------------------------------------------------------

/**
 * Item de GET /children/{id}/timeline (Timeline/Registros/LinhaDoTempo.cs).
 * Enquanto o status é "aguardando", o back esconde o autor (vem nulo) e `verificado` vem falso (D16).
 * "aguardando" junta a leitura em andamento e o lido à espera de conferência: só `statusDoDocumento` (LACUNA) separa.
 */
export const Registro = v.object({
  tipo: v.picklist(TIPO_DO_REGISTRO),
  status: v.picklist(STATUS_DO_REGISTRO),
  data: Instante,
  autor: v.nullable(Uuid),
  verificado: v.boolean(),
  documentId: Uuid,
  /** Só no registro "manual": a data que quem enviou informou. */
  dataInformada: v.nullable(Dia),
  /** Só no registro "manual": o tipo de documento informado. Texto de pessoa: escapar. */
  tipoInformado: v.nullable(v.string()),
  /** LACUNA: situação do documento por trás do registro. */
  statusDoDocumento: v.optional(v.picklist(STATUS_DO_DOCUMENTO)),
  /**
   * Desde d4f1cdb (LinhaDoTempo.cs:20,48,89): laboratório e data da coleta do cabeçalho, sem chamada extra. O back
   * manda também em laudo pendente de outra pessoa (o pedido era nulo, D16) e manda a coleta lida mesmo quando ela
   * ainda está "para confirmar".
   */
  laboratorio: v.optional(v.nullable(v.string())),
  dataColeta: v.optional(v.nullable(Dia)),
  /** LACUNA: itens ainda sem decisão. Nulo para quem não pode conferir. */
  itensAConferir: v.optional(v.nullable(Inteiro)),
  /** LACUNA: o que quem olha pode fazer com o documento (sem elas, o adaptador decide pela matriz). */
  podeAbrir: v.optional(v.boolean()),
  podeBaixar: v.optional(v.boolean()),
  /** Desde d4f1cdb: de que lado veio o documento. O back declara `string?`, então pode vir nulo. */
  origem: v.optional(v.nullable(v.picklist(ORIGEM))),
  /**
   * LACUNA (proposta nossa): a data do documento (coleta, ou a informada no registro à mão), pela qual o back corrigido
   * ordena a lista (decisão 4 da rodada 2). Nula: recusado, ou ainda sem data lida.
   */
  dataDoDocumento: v.optional(v.nullable(Dia)),
  /** LACUNA (proposta nossa; mesmo nome do Documento). */
  enviadoPorVoce: v.optional(v.boolean()),
  /**
   * Desde d4f1cdb (LinhaDoTempo.cs:85): quem olha enviou, ou validou, o documento. O back calcula sem olhar o estado:
   * vem verdadeiro também no laudo conferido e no que ainda está sendo lido. O adaptador cruza com a situação.
   */
  podeConferir: v.optional(v.boolean()),
  /** LACUNA (proposta nossa; mesmos nomes do Documento). */
  podeConferirTambem: v.optional(v.boolean()),
  conferencias: v.optional(v.array(ConferenciaFeita)),
  /** Desde d4f1cdb (LinhaDoTempo.cs:20,57): código da recusa, no registro recusado (que só quem enviou vê). */
  recusa: v.optional(v.nullable(v.string())),
  /** LACUNA (proposta nossa): a primeira página, pequena, para quem pode abrir. */
  miniatura: v.optional(v.nullable(ImagemEmbutida)),
})
export type Registro = v.InferOutput<typeof Registro>

export const LinhaDoTempo = pagina(Registro)
export type LinhaDoTempo = v.InferOutput<typeof LinhaDoTempo>

// ---------------------------------------------------------------------------------------------
// Alertas e escola (Alerts, School). Escola nunca recebe exame.
// ---------------------------------------------------------------------------------------------

/** Item de GET /children/{id}/alerts (Alerts/Alertas.cs). O texto é de pessoa: escapar. */
export const Alerta = v.object({
  alertId: Uuid,
  texto: v.string(),
  origem: v.picklist(ORIGEM),
  autor: Uuid,
  verificado: v.boolean(),
  criadoEm: Instante,
  encerradoEm: v.nullable(Instante),
  lido: v.boolean(),
  destinatarios: v.array(v.object({ userId: Uuid, cienteEm: v.nullable(Instante) })),
})
export type Alerta = v.InferOutput<typeof Alerta>

export const Alertas = v.object({ items: v.array(Alerta) })
export type Alertas = v.InferOutput<typeof Alertas>

/** POST /children/{id}/alerts, 201. */
export const AlertaCriado = v.object({ alertId: Uuid })
export type AlertaCriado = v.InferOutput<typeof AlertaCriado>

/** GET /children/{id}/school (School/VisaoEssencial/VisaoEssencial.cs). */
export const VisaoDaEscola = v.object({
  sobre: v.nullable(v.object({ conteudo: v.string(), criadoEm: Instante })),
  alertas: v.array(
    v.object({
      alertId: Uuid,
      texto: v.string(),
      origem: v.picklist(ORIGEM),
      criadoEm: Instante,
      lido: v.boolean(),
      /** LACUNA (proposta nossa; o nome de Alerta.destinatarios): a hora do ciente de quem pede, numa leitura só. */
      cienteEm: v.optional(v.nullable(Instante)),
    }),
  ),
  observacoes: v.array(
    v.object({ observacaoId: Uuid, tema: v.string(), texto: v.string(), autor: Uuid, criadoEm: Instante }),
  ),
})
export type VisaoDaEscola = v.InferOutput<typeof VisaoDaEscola>

/** POST /children/{id}/observations, 201 (School/Observacoes/EscreverObservacao.cs). */
export const ObservacaoCriada = v.object({ observacaoId: Uuid })
export type ObservacaoCriada = v.InferOutput<typeof ObservacaoCriada>

// ---------------------------------------------------------------------------------------------
// Pedidos. O back confere tudo de novo; estes tipos existem para a tela não mandar corpo errado.
// ---------------------------------------------------------------------------------------------

export interface PedirLink {
  email: string
  /** Formato FORMATO.celular. O back exige e-mail e celular juntos. */
  celular: string
}
export interface ConfirmarLink {
  token: string
  deviceId: string
  /**
   * Desde d4f1cdb (ConfirmarLink.cs:11, ConfirmarAparelho.cs:9, SessionIssuer.cs:16,22): computador usado por mais de
   * uma pessoa. A sessão dura 4 horas em vez de 30 dias; o aparelho continua confiável. Sem o campo, falso.
   */
  dispositivoCompartilhado?: boolean
}
export interface ConfirmarAparelho extends ConfirmarLink {
  codigo: string
}
/** Sem código: pede o código do dia. Com código: confirma. */
export interface CodigoDoDia {
  codigo?: string
}
export interface CriarHistorico {
  nome: string
  /** AAAA-MM-DD */
  dataNascimento: string
  /** PDF, JPEG ou PNG, até LIMITES.provaBytes. */
  certidao: Blob
  documentoResponsavel: Blob
}
export interface GravarSobre {
  conteudo: string
}
export interface Decidir {
  decisao: (typeof DECISAO)[number]
  /** Obrigatório em "corrigido". Fica na unidade padrão do exame. */
  valorCorrigido?: number | null
  /**
   * Desde d4f1cdb, obrigatória em "corrigido" (DecidirLeitura.cs:13,71-73): a unidade em que o valor foi digitado,
   * igual à unidade padrão do exame no catálogo (sem diferença de maiúsculas). O back não converte: sem ela, ou com
   * outra, 400 `decisao_invalida`. Exame fora do catálogo aceita qualquer unidade não vazia.
   */
  unidadeCorrigida?: string | null
}
export interface ConfirmarPagina {
  /** AAAA-MM-DD. Obrigatória quando a data da coleta não veio como "aceitar". */
  dataColeta?: string | null
}
/** LACUNA: POST /documents/{id}/confirm. A data vale para o laudo inteiro e fica gravada nele. */
export type ConfirmarLaudo = ConfirmarPagina
export interface RegistrarManual {
  /**
   * AAAA-MM-DD, não pode ser futura pelo dia de Brasília (RegistrarManual.cs:36).
   * Atenção: a data da coleta em ConfirmarPagina é conferida pelo dia em UTC (ConfirmarPagina.cs:105).
   */
  data: string
  /** De 1 a LIMITES.tipoInformado caracteres. */
  tipo: string
}
export interface EscreverObservacao {
  tema: string
  texto: string
}
