// A entrada inteira de uma tela da casa da criança (o fio descendo, o nome entrando em foco, a estrela de quem usa
// nascendo, as linhas do gráfico) só na primeira abertura dessa tela nesta sessão da aba. Nas seguintes, a tela entra
// direto: a médica vai e volta várias vezes entre a linha do tempo e um laudo, e cada volta custava uns 3 s de
// movimento. O efeito não muda; muda quantas vezes ele aparece.
//
// A moldura marca o elemento raiz da casa com `data-entrada="inteira"` ou `data-entrada="direta"` (e dá o mesmo
// valor por `useEntradaDaTela`, de topoDaCasa.ts): as peças que animam a entrada leem dali.
//
// A lista fica só na memória da aba (nada no armazenamento do navegador) e é esquecida quando a conta sai.
import { aoSair } from '../api/aoSair.ts'

export type EntradaDaTela = 'inteira' | 'direta'

const abertas = new Set<string>()
aoSair(() => abertas.clear())

/** A tela é a rota sem os ids de documento ou exame, mais a criança: dois laudos do Benício são a mesma tela. */
export function chaveDaTela(childId: string, idDaRota: string): string {
  return `${childId}|${idDaRota}`
}

export function entradaDaTela(chave: string): EntradaDaTela {
  return abertas.has(chave) ? 'direta' : 'inteira'
}

export function marcarTelaAberta(chave: string): void {
  abertas.add(chave)
}

/** O que a cena do fio recebe nesta visita: a chave que faz o fio descer do começo e o atraso antes de a ponta sair. */
export interface VisitaDaTela {
  /** A chave da navegação (location.key): uma visita por navegação. */
  visita: string
  entrada: EntradaDaTela
  chaveDaCena: string
  atraso: number
}

/**
 * Primeira abertura: a cena recebe uma chave nova, e o fio desce do começo. Nas seguintes, a chave e o atraso
 * continuam os da visita anterior: a cena não recomeça, e o fio continua de onde estava (já inteiro, quando a tela
 * de antes ficou aberta o bastante), em vez de descer de novo.
 */
export function proximaVisita(
  anterior: VisitaDaTela | null,
  visita: string,
  entrada: EntradaDaTela,
  atrasoDaPrimeira: number,
): VisitaDaTela {
  if (entrada === 'inteira' || anterior === null) return { visita, entrada, chaveDaCena: visita, atraso: atrasoDaPrimeira }
  return { visita, entrada, chaveDaCena: anterior.chaveDaCena, atraso: anterior.atraso }
}
