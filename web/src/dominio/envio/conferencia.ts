// Regras da conferência, sem tela e sem rede. Espelham o que o back aplica, para a tela não oferecer o que
// o back vai recusar e para dizer à pessoa, antes do clique, o que falta.
// Fonte (origin/kristina, backend/src/Sanduleak.Core/Modules/Exams):
// - Decidir/DecidirLeitura.cs: quais decisões cada item aceita;
// - ConfirmarPagina/ConfirmarPagina.cs: o que trava a confirmação e o que entra na curva.
//
// Nada aqui interpreta valor de exame. "Em dúvida" fala da LEITURA do laudo, nunca da saúde da criança.
import type { Decisao } from '../../../contrato/codigos.ts'
import type { Leitura, Leituras, PaginaDeLeituras } from '../../../contrato/esquemas.ts'
import { isoLocal } from '../formatar.ts'

/**
 * Decisões que o back aceita para um item.
 * - sem exame reconhecido: só "não é exame" (o valor impresso é descartado);
 * - com exame e valor já convertido: as três;
 * - com exame e sem valor convertido: "certo" não vale, porque não há valor para aceitar.
 */
export function decisoesPossiveis(item: Pick<Leitura, 'exameId' | 'valorPadrao'>): readonly Decisao[] {
  if (item.exameId === null) return ['nao_e_exame']
  if (item.valorPadrao === null) return ['corrigido', 'nao_e_exame']
  return ['certo', 'corrigido', 'nao_e_exame']
}

/** Item que a leitura deixou em dúvida: o back não confirma a página enquanto ele não tiver decisão. */
export function emDuvida(item: Pick<Leitura, 'situacao'>): boolean {
  return item.situacao === 'confirmar'
}

export function faltaDecidir(item: Pick<Leitura, 'situacao' | 'decisao'>): boolean {
  return item.situacao === 'confirmar' && item.decisao === null
}

/**
 * A decisão que vale para o item ao confirmar a página.
 * Item aceito pela leitura e sem decisão conta como "certo" (o back faz o mesmo).
 */
export function decisaoQueVale(item: Pick<Leitura, 'situacao' | 'decisao'>): Decisao | null {
  if (item.decisao !== null) return item.decisao
  return item.situacao === 'aceitar' ? 'certo' : null
}

/**
 * O valor que vai para a curva quando a página for confirmada, ou null se o item não entra.
 * Não entra: item sem exame reconhecido, item marcado "não é exame", item ainda sem decisão e item
 * aceito sem valor convertido (o back pula em silêncio).
 */
export function valorQueEntra(
  item: Pick<Leitura, 'exameId' | 'situacao' | 'decisao' | 'valorPadrao' | 'valorCorrigido'>,
): number | null {
  if (item.exameId === null) return null
  const decisao = decisaoQueVale(item)
  if (decisao === 'corrigido') return item.valorCorrigido
  if (decisao === 'certo') return item.valorPadrao
  return null
}

/**
 * Unidade em que o valor corrigido será gravado.
 * O back grava a correção na unidade padrão do exame no catálogo, mas só informa essa unidade no item quando
 * a leitura conseguiu converter. Quando ela vem nula, a tela pode buscar a unidade na lista de exames da
 * criança (`unidadeDoCatalogo`); se nem assim houver, a unidade é desconhecida e a tela não deve aceitar
 * correção sem dizer isso à pessoa.
 */
export function unidadeDaCorrecao(
  item: Pick<Leitura, 'unidadePadrao'>,
  unidadeDoCatalogo: string | null = null,
): { unidade: string; conhecida: true } | { unidade: null; conhecida: false } {
  const unidade = item.unidadePadrao ?? unidadeDoCatalogo
  return unidade === null ? { unidade: null, conhecida: false } : { unidade, conhecida: true }
}

/** A unidade impressa no laudo é diferente daquela em que a correção será gravada. A tela precisa avisar. */
export function unidadeImpressaDifere(item: Pick<Leitura, 'impresso'>, unidadeDeGravacao: string): boolean {
  const impressa = item.impresso.unidade
  if (impressa === null) return false
  return normalizarUnidade(impressa) !== normalizarUnidade(unidadeDeGravacao)
}

function normalizarUnidade(texto: string): string {
  return texto.replace(/\s+/g, '').toLowerCase()
}

/**
 * A data da coleta precisa ser informada por quem confere?
 * O back só usa a data lida quando ela veio como "aceitar". Em qualquer outro caso (sem cabeçalho, sem data,
 * data em dúvida) exige a data no pedido de confirmação de CADA página.
 */
export function precisaInformarDataDaColeta(leituras: Pick<Leituras, 'dataColeta'>): boolean {
  return leituras.dataColeta === null || leituras.dataColeta.situacao !== 'aceitar' || leituras.dataColeta.valor === null
}

export type ProblemaDaData = 'vazia' | 'formato' | 'futura'

/**
 * Confere a data informada como o back confere: AAAA-MM-DD, dia que existe, e não depois de hoje.
 * `hojeUtc` é o dia de hoje em UTC (AAAA-MM-DD), porque é com ele que o back compara.
 */
export function problemaDaDataInformada(data: string | null | undefined, hojeUtc: string): ProblemaDaData | null {
  if (data === null || data === undefined || data.trim() === '') return 'vazia'
  const partes = /^(\d{4})-(\d{2})-(\d{2})$/.exec(data)
  if (!partes) return 'formato'
  const [ano, mes, dia] = [Number(partes[1]), Number(partes[2]), Number(partes[3])]
  const conferida = new Date(Date.UTC(ano, mes - 1, dia))
  if (conferida.getUTCFullYear() !== ano || conferida.getUTCMonth() !== mes - 1 || conferida.getUTCDate() !== dia) {
    return 'formato'
  }
  if (ano < 1) return 'formato'
  return data > hojeUtc ? 'futura' : null
}

/** O dia de hoje em UTC, no formato que o back compara. */
export function hojeEmUtc(agora: Date = new Date()): string {
  return agora.toISOString().slice(0, 10)
}

/**
 * O "hoje" mais estrito entre o dia local e o dia em UTC. O back confere a data da coleta em UTC e o registro à mão
 * no dia de Brasília; das 21h à meia-noite em Brasília o dia em UTC já é amanhã. A tela fica com o menor dos dois:
 * nunca aceita uma data que um dos lados recusaria, e nunca deixa passar o amanhã.
 */
export function hojeMaisEstrito(agora: Date = new Date()): string {
  const utc = hojeEmUtc(agora)
  const local = isoLocal(agora)
  return local < utc ? local : utc
}

export type Pendencia =
  /** A página ainda não terminou de ser lida, ou a leitura dela falhou: não há o que confirmar. */
  | { tipo: 'pagina_nao_pronta' }
  | { tipo: 'pagina_ja_confirmada' }
  /** Itens em dúvida sem decisão, na ordem do laudo. */
  | { tipo: 'decisoes'; itens: readonly string[] }
  | { tipo: 'data_da_coleta'; problema: ProblemaDaData }

/**
 * O que falta para confirmar uma página. Lista vazia: pode confirmar.
 * A ordem é a mesma em que o back responde, para o primeiro item ser o que ele acusaria.
 */
export function faltaParaConfirmar(
  pagina: PaginaDeLeituras,
  leituras: Pick<Leituras, 'dataColeta'>,
  dataInformada: string | null | undefined,
  hojeUtc: string,
): readonly Pendencia[] {
  if (pagina.estado !== 'pronta') return [{ tipo: 'pagina_nao_pronta' }]
  if (pagina.confirmada) return [{ tipo: 'pagina_ja_confirmada' }]
  const faltam: Pendencia[] = []
  const semDecisao = pagina.itens.filter(faltaDecidir).map((item) => item.readingId)
  if (semDecisao.length > 0) faltam.push({ tipo: 'decisoes', itens: semDecisao })
  if (precisaInformarDataDaColeta(leituras)) {
    const problema = problemaDaDataInformada(dataInformada, hojeUtc)
    if (problema !== null) faltam.push({ tipo: 'data_da_coleta', problema })
  }
  return faltam
}

export interface Resumo {
  paginas: number
  /** Páginas lidas que esperam confirmação. */
  paginasAConfirmar: number
  paginasConfirmadas: number
  /** Páginas ainda em leitura. */
  paginasEmLeitura: number
  /** Páginas cuja leitura falhou. Não travam o documento. */
  paginasQueFalharam: number
  itens: number
  /** Itens que a leitura deixou em dúvida, com ou sem decisão. */
  itensEmDuvida: number
  /** Itens em dúvida ainda sem decisão. */
  itensSemDecisao: number
}

export function resumir(leituras: Pick<Leituras, 'paginas'>): Resumo {
  const resumo: Resumo = {
    paginas: leituras.paginas.length,
    paginasAConfirmar: 0,
    paginasConfirmadas: 0,
    paginasEmLeitura: 0,
    paginasQueFalharam: 0,
    itens: 0,
    itensEmDuvida: 0,
    itensSemDecisao: 0,
  }
  for (const pagina of leituras.paginas) {
    if (pagina.confirmada) resumo.paginasConfirmadas += 1
    else if (pagina.estado === 'pronta') resumo.paginasAConfirmar += 1
    else if (pagina.estado === 'falhou') resumo.paginasQueFalharam += 1
    else resumo.paginasEmLeitura += 1
    resumo.itens += pagina.itens.length
    if (pagina.confirmada) continue
    for (const item of pagina.itens) {
      if (emDuvida(item)) resumo.itensEmDuvida += 1
      if (faltaDecidir(item)) resumo.itensSemDecisao += 1
    }
  }
  return resumo
}

/** O próximo item em dúvida sem decisão, na ordem do laudo, para a tela levar a pessoa até ele. */
export function proximoSemDecisao(leituras: Pick<Leituras, 'paginas'>): { pagina: number; readingId: string } | null {
  for (const pagina of leituras.paginas) {
    if (pagina.confirmada || pagina.estado !== 'pronta') continue
    const item = pagina.itens.find(faltaDecidir)
    if (item) return { pagina: pagina.numero, readingId: item.readingId }
  }
  return null
}

/** A próxima página lida que ainda espera confirmação. */
export function proximaPaginaAConfirmar(leituras: Pick<Leituras, 'paginas'>): number | null {
  return leituras.paginas.find((pagina) => pagina.estado === 'pronta' && !pagina.confirmada)?.numero ?? null
}
