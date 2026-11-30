// Tabela das rotas que o front usa. É lida pelo cliente (src/api), pelo duplo e pelos testes de contrato,
// para os três falarem das mesmas rotas com os mesmos esquemas.
// Fonte: os arquivos *Endpoints.cs de origin/kristina (d4f1cdb). Aqui ficam só as rotas dos 4 fluxos do MVP e do mínimo
// em volta (entrar, crianças, baixar). Convites, concessões, link de visita, alerta novo, registro de acessos
// e fila do time entram quando as telas deles forem feitas.
import type { GenericSchema } from 'valibot'
import type { CodigoDeErro } from './codigos.ts'
import * as e from './esquemas.ts'

export const PREFIXO = '/api/v1'

export type Metodo = 'GET' | 'POST' | 'PATCH' | 'DELETE'

/** Corpo de uma resposta de sucesso: um esquema JSON, nada, ou um arquivo. */
export type Corpo = GenericSchema | null | 'png' | 'pdf'

export interface Rota {
  metodo: Metodo
  /** Caminho com {parametros}, sem o prefixo. */
  caminho: string
  /** Cada status de sucesso e o que vem no corpo. */
  respostas: Readonly<Record<number, Corpo>>
  /**
   * Erros com código próprio que a tela trata nesta rota. Não entram aqui, porque valem para todas:
   * 401 (sem sessão), 404 (não existe ou sem permissão), 429 (limite), 403 `origem_invalida`, e os do
   * framework sem código: 400 com corpo ausente ou quebrado, 405 e 415. Rota que recebe corpo JSON exige o
   * corpo mesmo vazio (`{}`): o cliente de src/api sempre manda.
   */
  erros: readonly CodigoDeErro[]
  /** Conta no limite de pedidos de login (5 por minuto por endereço, somados). */
  limitada?: true
  /** Rota de criança: sem permissão responde 404, igual a recurso que não existe. */
  deCrianca?: true
  /** Só responde depois do código do dia (403 codigo_do_dia; 423 downloads_travados). */
  pedeCodigoDoDia?: true
  /** Ainda não existe no back: nasce no pull request das lacunas. */
  lacuna?: true
  /**
   * Existe no back da dev (d4f1cdb) e não no da demonstração (origin/arthur-correcoes-back): lá dá 404 sem código, e o
   * front cai no caminho de reserva. Sai quando o Kristen juntar os dois backs.
   */
  soNaDev?: true
}

export const ROTAS = {
  // Entrada
  pedirLink: {
    metodo: 'POST',
    caminho: '/auth/link',
    respostas: { 202: null },
    erros: ['dados_invalidos'],
    limitada: true,
  },
  confirmarLink: {
    metodo: 'POST',
    caminho: '/auth/link/confirm',
    respostas: { 204: null, 202: e.PrecisaCodigo },
    // Formato errado também volta como link_invalido (ConfirmarLink.cs:28-30). O corpo aceita
    // `dispositivoCompartilhado` (sessão de 4 horas), como o de confirmarAparelho.
    erros: ['link_invalido'],
    limitada: true,
  },
  confirmarAparelho: {
    metodo: 'POST',
    caminho: '/auth/device/confirm',
    respostas: { 204: null },
    erros: ['codigo_invalido', 'link_invalido'],
    limitada: true,
  },
  codigoDoDia: {
    metodo: 'POST',
    caminho: '/auth/step-up',
    respostas: { 202: null, 204: null },
    erros: ['codigo_invalido'],
    limitada: true,
  },
  sair: { metodo: 'POST', caminho: '/auth/logout', respostas: { 204: null }, erros: [] },
  // Desde d4f1cdb (IdentityEndpoints.cs:22). Sem sessão, 401.
  eu: { metodo: 'GET', caminho: '/me', respostas: { 200: e.Eu }, erros: [], soNaDev: true },

  // Crianças
  minhasCriancas: {
    metodo: 'GET',
    caminho: '/me/children',
    respostas: { 200: e.MinhasCriancas },
    // Cursor ilegível é ignorado aqui (MinhasCriancas.cs:24); só a linha do tempo responde cursor_invalido.
    erros: [],
  },
  criarHistorico: {
    metodo: 'POST',
    caminho: '/children',
    respostas: { 201: e.CriancaCriada },
    erros: ['dados_invalidos'],
  },
  sobre: {
    metodo: 'GET',
    caminho: '/children/{childId}/about',
    respostas: { 200: e.SobreACrianca },
    erros: [],
    deCrianca: true,
  },
  gravarSobre: {
    metodo: 'POST',
    caminho: '/children/{childId}/about',
    respostas: { 201: e.SobreGravado },
    erros: ['dados_invalidos'],
    deCrianca: true,
  },
  pessoas: {
    metodo: 'GET',
    caminho: '/children/{childId}/people',
    respostas: { 200: e.Pessoas },
    erros: [],
    deCrianca: true,
    lacuna: true,
  },

  // Documento: enviar, acompanhar, conferir
  enviarDocumento: {
    metodo: 'POST',
    caminho: '/children/{childId}/documents',
    respostas: { 202: e.DocumentoEnviado },
    erros: ['tamanho_ausente', 'grande_demais', 'motor_ocupado', 'motor_indisponivel', 'motor_falhou'],
    deCrianca: true,
  },
  documento: {
    metodo: 'GET',
    caminho: '/documents/{documentId}',
    respostas: { 200: e.Documento },
    erros: [],
    deCrianca: true,
  },
  paginaDoDocumento: {
    metodo: 'GET',
    caminho: '/documents/{documentId}/pages/{n}',
    respostas: { 200: 'png' },
    erros: [],
    deCrianca: true,
  },
  leituras: {
    metodo: 'GET',
    caminho: '/documents/{documentId}/readings',
    respostas: { 200: e.Leituras },
    erros: [],
    deCrianca: true,
  },
  /** Em "corrigido", o corpo leva `unidadeCorrigida`, a unidade padrão do exame (desde d4f1cdb; sem ela, 400). */
  decidir: {
    metodo: 'POST',
    caminho: '/readings/{readingId}/decision',
    respostas: { 204: null },
    erros: ['decisao_invalida', 'pagina_ja_confirmada'],
    deCrianca: true,
  },
  confirmarPagina: {
    metodo: 'POST',
    caminho: '/documents/{documentId}/pages/{n}/confirm',
    respostas: { 201: e.PaginaConfirmada },
    erros: ['decisoes_pendentes', 'pagina_ja_confirmada', 'data_coleta_obrigatoria'],
    deCrianca: true,
  },
  /** LACUNA (proposta nossa): uma confirmação para o laudo inteiro, com a data da coleta gravada nele. */
  confirmarLaudo: {
    metodo: 'POST',
    caminho: '/documents/{documentId}/confirm',
    respostas: { 201: e.PaginaConfirmada },
    erros: ['decisoes_pendentes', 'pagina_ja_confirmada', 'data_coleta_obrigatoria'],
    deCrianca: true,
    lacuna: true,
  },
  /**
   * Desde d4f1cdb (Documents/Descartar/DescartarDocumento.cs, ação DescartarDocumento): tira o laudo ainda não
   * confirmado. A família descarta qualquer um, até o enviado por outra pessoa; os outros, só o que enviaram (senão,
   * 404). Estado final, página confirmada ou registro à mão: 409 `pagina_ja_confirmada` (descartar de novo também). O
   * documento vira "descartado" e passa a dar 404 em toda rota.
   */
  descartarLaudo: {
    metodo: 'POST',
    caminho: '/documents/{documentId}/discard',
    respostas: { 204: null },
    erros: ['pagina_ja_confirmada'],
    deCrianca: true,
    soNaDev: true,
  },
  /**
   * "Conferir também": o profissional nível tudo valida o laudo da família (Documents/Validar/ValidarDocumento.cs, D17).
   * No back de hoje a validação só dá o direito de decidir; o corrigido passa a contá-la como conferência.
   */
  conferirTambem: {
    metodo: 'POST',
    caminho: '/documents/{documentId}/validate',
    respostas: { 204: null },
    erros: ['documento_de_profissional'],
    deCrianca: true,
  },
  registrarManual: {
    metodo: 'POST',
    caminho: '/documents/{documentId}/manual',
    respostas: { 201: e.ManualRegistrado },
    erros: ['documento_com_leitura', 'dados_invalidos'],
    deCrianca: true,
  },

  // Exames e curva
  exames: {
    metodo: 'GET',
    caminho: '/children/{childId}/exams',
    respostas: { 200: e.Exames },
    erros: [],
    deCrianca: true,
  },
  serie: {
    metodo: 'GET',
    caminho: '/children/{childId}/exams/{exameId}/series',
    respostas: { 200: e.Serie },
    erros: [],
    deCrianca: true,
  },
  /**
   * Desde d4f1cdb (ExamsEndpoints.cs:23, SerieDoExame.cs:58): várias séries numa leitura só, com `codes=a,b` na
   * consulta (sem ela, todas). `codes` vazio ou com código de mais de 64 caracteres: 400 `dados_invalidos`.
   */
  series: {
    metodo: 'GET',
    caminho: '/children/{childId}/exams/series',
    respostas: { 200: e.Series },
    erros: ['dados_invalidos'],
    deCrianca: true,
    soNaDev: true,
  },

  // Linha do tempo
  linhaDoTempo: {
    metodo: 'GET',
    caminho: '/children/{childId}/timeline',
    respostas: { 200: e.LinhaDoTempo },
    erros: ['cursor_invalido'],
    deCrianca: true,
  },

  // Alertas e escola
  alertas: {
    metodo: 'GET',
    caminho: '/children/{childId}/alerts',
    respostas: { 200: e.Alertas },
    erros: [],
    deCrianca: true,
  },
  ciente: {
    metodo: 'POST',
    caminho: '/alerts/{alertId}/ack',
    respostas: { 204: null },
    erros: [],
    deCrianca: true,
  },
  visaoDaEscola: {
    metodo: 'GET',
    caminho: '/children/{childId}/school',
    respostas: { 200: e.VisaoDaEscola },
    erros: [],
    deCrianca: true,
  },
  escreverObservacao: {
    metodo: 'POST',
    caminho: '/children/{childId}/observations',
    respostas: { 201: e.ObservacaoCriada },
    erros: ['dados_invalidos'],
    deCrianca: true,
  },

  // Baixar
  baixarCopiaLimpa: {
    metodo: 'GET',
    caminho: '/documents/{documentId}/download',
    respostas: { 200: 'pdf' },
    erros: ['codigo_do_dia', 'downloads_travados'],
    deCrianca: true,
    pedeCodigoDoDia: true,
  },
  baixarLinhaDoTempo: {
    metodo: 'GET',
    caminho: '/children/{childId}/downloads/timeline.pdf',
    respostas: { 200: 'pdf' },
    erros: ['codigo_do_dia', 'downloads_travados'],
    deCrianca: true,
    pedeCodigoDoDia: true,
  },
} as const satisfies Record<string, Rota>

export type NomeDaRota = keyof typeof ROTAS

/** Troca os {parametros} do caminho e põe o prefixo. Parâmetro que falta é erro de programação. */
export function montar(caminho: string, parametros: Readonly<Record<string, string | number>> = {}): string {
  const pronto = caminho.replace(/\{(\w+)\}/g, (_, nome: string) => {
    const valor = parametros[nome]
    if (valor === undefined) throw new Error(`Falta o parâmetro ${nome} em ${caminho}`)
    return encodeURIComponent(String(valor))
  })
  return PREFIXO + pronto
}
