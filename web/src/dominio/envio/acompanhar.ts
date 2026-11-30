// Quando consultar de novo um documento que está sendo lido. Sem tela e sem rede.
//
// Por que existe: cada consulta permitida ao back grava um evento no registro de acessos, que a família vê.
// Consultar a cada 2 segundos sem parar deixaria 30 linhas por minuto nesse registro. Então o front:
// - só consulta enquanto a leitura anda (os quatro estados de STATUS_EM_ANDAMENTO);
// - espaça as consultas conforme o tempo passa;
// - para com a aba oculta e retoma quando ela volta, consultando antes de concluir qualquer coisa;
// - desiste, com mensagem, quando nada muda por tempo demais com a aba à vista (um documento pode ficar preso em
//   "lendo"). O tempo com a aba oculta não conta: ninguém estava olhando, e a tela não consultou.
import { STATUS_EM_ANDAMENTO, type StatusDoDocumento } from '../../../contrato/codigos.ts'
import type { Documento } from '../../../contrato/esquemas.ts'

export function emAndamento(status: StatusDoDocumento): boolean {
  return (STATUS_EM_ANDAMENTO as readonly StatusDoDocumento[]).includes(status)
}

/**
 * Tempos da espera, em milissegundos. São escolha do front (estimativa de 26/11/2026), não regra do back:
 * - o consultor do back busca novidade do leitor a cada 2 s, então menos que isso não traz nada novo;
 * - nas leituras gravadas pelo time, a página mais demorada levou cerca de 300 s; o limite sem novidade
 *   fica um pouco acima disso.
 */
export const ESPERA = {
  degraus: [
    { ate: 30_000, intervalo: 2_000 },
    { ate: 120_000, intervalo: 4_000 },
    { ate: Number.POSITIVE_INFINITY, intervalo: 8_000 },
  ],
  semNovidadeMaxima: 360_000,
} as const

/** Intervalo até a próxima consulta, dado o tempo desde o envio. */
export function intervaloDeConsulta(desdeOEnvioMs: number): number {
  for (const degrau of ESPERA.degraus) {
    if (desdeOEnvioMs < degrau.ate) return degrau.intervalo
  }
  return 8_000
}

export type ProximoPasso =
  | { tipo: 'consultar'; emMs: number }
  | { tipo: 'parar'; motivo: 'terminou' | 'aba_oculta' | 'espera_esgotada' }

export interface Situacao {
  status: StatusDoDocumento
  /** Tempo desde o envio (ou desde que a tela começou a acompanhar). */
  desdeOEnvioMs: number
  /** Tempo desde a última mudança vista no documento. */
  semNovidadeHaMs: number
  abaVisivel: boolean
}

export function proximoPasso(situacao: Situacao): ProximoPasso {
  if (!emAndamento(situacao.status)) return { tipo: 'parar', motivo: 'terminou' }
  // A aba antes da espera: com ela oculta não se conclui que "nada mudou", porque ninguém consultou.
  if (!situacao.abaVisivel) return { tipo: 'parar', motivo: 'aba_oculta' }
  if (situacao.semNovidadeHaMs >= ESPERA.semNovidadeMaxima) return { tipo: 'parar', motivo: 'espera_esgotada' }
  return { tipo: 'consultar', emMs: intervaloDeConsulta(situacao.desdeOEnvioMs) }
}

/**
 * O relógio da espera de um documento em leitura, guardado pela tela que acompanha: desde quando acompanha (para o
 * intervalo), a última novidade vista e desde quando a aba está oculta. Ao voltar a aba, a espera recomeça: a tela
 * consulta de novo antes de dizer qualquer coisa (achado I5 da revisão de 29/11/2026: sete minutos no WhatsApp
 * não são "nada mudou nos últimos 6 minutos").
 */
export interface RelogioDaEspera {
  desde: number
  ultimaNovidade: number
  /** Desde quando a aba está oculta. Nulo com ela à vista. */
  ocultaDesde: number | null
}

export function relogioNovo(agora: number, abaVisivel = true): RelogioDaEspera {
  return { desde: agora, ultimaNovidade: agora, ocultaDesde: abaVisivel ? null : agora }
}

/** A aba mudou de visibilidade. Na volta, o tempo oculto não conta: a espera recomeça agora. */
export function aoMudarAAba(relogio: RelogioDaEspera, abaVisivel: boolean, agora: number): RelogioDaEspera {
  if (!abaVisivel) return relogio.ocultaDesde === null ? { ...relogio, ocultaDesde: agora } : relogio
  if (relogio.ocultaDesde === null) return relogio
  return { ...relogio, ocultaDesde: null, ultimaNovidade: agora }
}

/** Houve novidade no documento (a marca do andamento mudou). */
export function aoVerNovidade(relogio: RelogioDaEspera, agora: number): RelogioDaEspera {
  return { ...relogio, ultimaNovidade: agora }
}

/** A situação da espera para a tela, pelas mesmas regras de `proximoPasso`. */
export function situacaoDaEspera(
  status: StatusDoDocumento,
  relogio: RelogioDaEspera,
  agora: number,
): 'consultando' | 'aba_oculta' | 'espera_esgotada' | 'terminou' {
  const passo = proximoPasso({
    status,
    desdeOEnvioMs: agora - relogio.desde,
    semNovidadeHaMs: agora - relogio.ultimaNovidade,
    abaVisivel: relogio.ocultaDesde === null,
  })
  return passo.tipo === 'consultar' ? 'consultando' : passo.motivo
}

/**
 * Uma marca curta do andamento do documento. Mudou a marca, houve novidade (status ou alguma página andou).
 * Serve para medir "sem novidade há quanto tempo".
 */
export function marcaDoAndamento(documento: Pick<Documento, 'status' | 'totalDePaginas' | 'paginas'>): string {
  const paginas = documento.paginas.map((p) => `${p.numero}:${p.estado}:${p.confirmada ? 1 : 0}`).join(',')
  return `${documento.status}|${documento.totalDePaginas ?? '?'}|${paginas}`
}

export interface Andamento {
  /** Páginas já lidas (prontas ou que falharam). */
  lidas: number
  /** Total de páginas, quando o leitor já contou. */
  total: number | null
}

/** Quantas páginas já passaram pela leitura, para a tela mostrar "página 2 de 3". Sem porcentagem inventada. */
export function andamentoDaLeitura(documento: Pick<Documento, 'totalDePaginas' | 'paginas'>): Andamento {
  const lidas = documento.paginas.filter((p) => p.estado === 'pronta' || p.estado === 'falhou').length
  return { lidas, total: documento.totalDePaginas }
}
