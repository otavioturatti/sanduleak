// As decisões de Exames que não são desenho (o desenho fica em dominio/curva/grafico.ts), puras, para a tela e os
// testes. Nada aqui interpreta valor de exame.
import { aoSair } from '../../api/aoSair.ts'
import type { PontoDaSerie, Registro } from '../../api/modelos.ts'

/**
 * Para onde "Ver o laudo" de um ponto leva, ou nulo quando quem olha não pode abrir a página: aí a tela diz por que,
 * sem dizer nada do laudo (GRAFICO.laudoNaoAbre). A médica nível tudo abre na tela de conferir o laudo da família que
 * nenhum médico conferiu, para conferir também; só quando o back diz isso (a lista de conferências veio). O resto
 * abre o registro.
 */
export function laudoDoPonto(ponto: PontoDaSerie, childId: string, confereTambem: boolean): string | null {
  if (!ponto.podeVerLaudo) return null
  const conferir = confereTambem && ponto.semConferenciaDoMedico === true
  return `/c/${childId}/${conferir ? 'laudo' : 'registro'}/${ponto.documentId}`
}

/** De onde veio o ponto em destaque: o mouse sobre ele, o foco do teclado nele ou a linha dele na tabela. */
export type OrigemDoDestaque = 'mouse' | 'teclado' | 'tabela'

/** O ponto em destaque no gráfico: acende e mostra o resumo curto (data, valor, laboratório). */
export interface Destaque {
  indice: number
  origem: OrigemDoDestaque
}

/**
 * O destaque depois que uma origem sai de um ponto: só apaga o que aquela origem acendeu. Passar o mouse num ponto
 * não apaga o que o teclado escolheu, e sair da linha da tabela não apaga o ponto sob o mouse.
 */
export function apagarDestaque(atual: Destaque | null, indice: number, origem: OrigemDoDestaque): Destaque | null {
  return atual && atual.indice === indice && atual.origem === origem ? null : atual
}

/**
 * As crianças cujo gráfico já abriu nesta visita. A linha do gráfico se desenha, trecho por trecho, só na primeira
 * vez: a médica vai e volta entre a lista e os gráficos, e a espera de 2 a 4 s até a última linha vira custo nas
 * outras. Fica na memória da aba, não no navegador: nada sobre a criança é guardado, e recarregar a página começa de novo.
 */
const JA_ENTROU = new Set<string>()
// A próxima conta na mesma aba começa do zero: a linha se desenha de novo na primeira vez dela.
aoSair(() => JA_ENTROU.clear())

/** O gráfico desta criança ainda não abriu nesta visita: a linha se desenha. */
export function primeiraEntrada(childId: string): boolean {
  return !JA_ENTROU.has(childId)
}

/** O gráfico desta criança abriu: das próximas vezes, a linha aparece inteira. */
export function marcarEntrada(childId: string): void {
  JA_ENTROU.add(childId)
}

/**
 * O laudo de quem usa ainda não foi confirmado, e por isso os valores dele não estão em Exames: espera a conferência
 * (a leitura terminou) ou talvez espere (o back não diz se a leitura terminou). O aviso de Exames diz só o que é
 * verdade nos dois casos: os valores aparecem quando o laudo for confirmado.
 */
export function aindaNaoConfirmado(registro: Registro): boolean {
  return registro.situacao === 'aguardando' && (registro.esperaPorVoce || registro.podeEsperarPorVoce)
}
