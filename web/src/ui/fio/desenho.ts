// A conta do desenho do fio, sem tela: o mesmo que maquetes/fio.js faz, mais o caso de a lista mudar depois.
// O fio é uma fila de trechos (a entrada, e em cada item um trecho antes do ponto e um depois). A ponta desce de
// uma vez só, desacelerando (saída cúbica): cada trecho começa quando a ponta chega nele e dura o que ela leva
// para atravessá-lo.

/** Quando um trecho começa e quanto dura, em segundos. */
export interface TempoDoTrecho {
  inicio: number
  duracao: number
  /** O instante em que a ponta chega ao fim do trecho (o ponto do item pulsa aí). */
  chega: number
}

export interface PlanoDoDesenho {
  trechos: TempoDoTrecho[]
  /** Quando a ponta para, contando a partir de agora. */
  fim: number
  /** O comprimento total desenhado ao fim deste plano. */
  total: number
}

/** Saída cúbica: quanto do caminho a ponta já fez no instante t de uma descida de duração T. */
export function fracaoNoInstante(t: number, duracao: number): number {
  if (duracao <= 0) return 1
  const u = Math.min(1, Math.max(0, t / duracao))
  return 1 - Math.pow(1 - u, 3)
}

/** O inverso: o instante em que a ponta chega a uma fração do caminho. */
export function instanteDaFracao(fracao: number, duracao: number): number {
  const f = Math.min(1, Math.max(0, fracao))
  return duracao * (1 - Math.pow(1 - f, 1 / 3))
}

/**
 * Planeja a descida.
 * @param comprimentos o comprimento de cada trecho, na ordem do fio
 * @param duracao quanto a descida inteira leva (o --fio-tempo do sistema, 1,8 s)
 * @param atraso quanto esperar antes de a ponta sair (o nome entra em foco primeiro)
 * @param jaDesenhado quanto do fio já estava na tela: esses trechos aparecem inteiros, e a ponta continua dali,
 *   numa descida proporcional ao que falta (a lista que chega depois do "Buscando" não refaz o fio de cima)
 */
export function planejarDesenho(
  comprimentos: readonly number[],
  duracao: number,
  atraso: number,
  jaDesenhado = 0,
): PlanoDoDesenho {
  const total = comprimentos.reduce((soma, c) => soma + Math.max(0, c), 0)
  const partida = Math.min(Math.max(0, jaDesenhado), total)
  const falta = total - partida
  // A descida que continua dura o proporcional ao que falta, sem ficar curta demais para se ver.
  const tempo = partida > 0 ? Math.max(Math.min(duracao, 0.5), (duracao * falta) / Math.max(total, 1)) : duracao
  const espera = partida > 0 ? 0 : atraso
  const quando = (s: number) => espera + instanteDaFracao(falta > 0 ? (s - partida) / falta : 1, tempo)

  let andado = 0
  const trechos = comprimentos.map((bruto) => {
    const c = Math.max(0, bruto)
    const de = andado
    const ate = andado + c
    andado = ate
    if (ate <= partida || c === 0) return { inicio: 0, duracao: 0, chega: ate <= partida ? 0 : quando(ate) }
    // Trecho que a ponta já tinha começado: recomeça do ponto de partida, sem esperar.
    const inicio = de < partida ? espera : quando(de)
    const fim = quando(ate)
    return { inicio, duracao: Math.max(0, fim - inicio), chega: fim }
  })
  return { trechos, fim: falta > 0 ? espera + tempo : 0, total }
}

/** Quanto do fio estava desenhado num instante, dado o plano que começou em `desde` (segundos). */
export function desenhadoAte(plano: PlanoDoDesenho, comprimentos: readonly number[], decorrido: number): number {
  let soma = 0
  plano.trechos.forEach((trecho, i) => {
    const c = Math.max(0, comprimentos[i] ?? 0)
    if (trecho.duracao === 0) {
      if (decorrido >= trecho.inicio) soma += c
      return
    }
    const parte = Math.min(1, Math.max(0, (decorrido - trecho.inicio) / trecho.duracao))
    soma += c * parte
  })
  return soma
}

export interface Ponto {
  x: number
  y: number
}

/**
 * O caminho do fio de entrada: sai da ponta da pipa, desce, faz a curva até a vertical do fio da lista e segue
 * reto até o alto da lista. Mesma curva de maquetes/07-o-fio.html (topo de 176 px): ela desce pelo menos 64 px
 * e mais quanto maior a distância até o fio, e não passa do alto da lista. Pipa na vertical do fio (topo curto):
 * caminho reto.
 */
export function caminhoDaEntrada(ponta: Ponto, alvo: Ponto): string {
  const f = (n: number) => String(Math.round(n * 10) / 10)
  if (alvo.y <= ponta.y) return ''
  const distancia = Math.abs(ponta.x - alvo.x)
  if (distancia < 0.5) return `M${f(ponta.x)} ${f(ponta.y)} L${f(alvo.x)} ${f(alvo.y)}`
  const fimDaCurva = Math.min(alvo.y, Math.round(ponta.y + Math.max(64, distancia * 0.88)))
  const altura = fimDaCurva - ponta.y
  const reta = alvo.y > fimDaCurva ? ` L${f(alvo.x)} ${f(alvo.y)}` : ''
  return (
    `M${f(ponta.x)} ${f(ponta.y)} ` +
    `C${f(ponta.x)} ${f(ponta.y + (altura * 19) / 36)} ${f(alvo.x)} ${f(ponta.y + (altura * 7) / 18)} ${f(alvo.x)} ${f(fimDaCurva)}` +
    reta
  )
}
