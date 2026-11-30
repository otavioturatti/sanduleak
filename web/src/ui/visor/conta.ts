// A conta do visor, sem tela: onde o papel fica dentro da janela, quanto ele pode crescer e até onde pode andar.
// O papel abre do alto (no computador, na largura da janela; no telefone, em tamanho de leitura); quem move e chega
// perto é a pessoa. O sistema nunca leva o papel até uma linha nem marca nada nele.

export interface Tamanho {
  largura: number
  altura: number
}

/** O papel na janela: a largura da página na tela e o deslocamento do canto de cima (0 ou negativo). */
export interface Vista {
  largura: number
  x: number
  y: number
}

/** Largura de leitura da página: 992 px no computador (cerca de 0,8), 694 px no telefone (cerca de 0,56). */
export const LARGURA_DE_LEITURA = { computador: 992, telefone: 694 } as const
/** Quanto cada "Mais perto" ou "Mais longe" muda. */
export const PASSO_DE_ZOOM = 1.25

/** Altura da página sobre a largura. Sem a imagem carregada, a de um A4. */
export const PROPORCAO_A4 = 297 / 210

/** A largura em que a página inteira cabe na janela. */
export function larguraDaPaginaInteira(janela: Tamanho, proporcao: number): number {
  if (janela.largura <= 0 || janela.altura <= 0) return 0
  return Math.min(janela.largura, janela.altura / proporcao)
}

/** O menor e o maior tamanho do papel: da página inteira a duas vezes o tamanho de leitura. */
export function limitesDaLargura(janela: Tamanho, proporcao: number, leitura: number): { min: number; max: number } {
  const inteira = larguraDaPaginaInteira(janela, proporcao)
  return { min: Math.min(inteira || leitura, leitura), max: leitura * 2 }
}

/**
 * Prende o papel na janela: ele não sai pela esquerda nem por cima além do canto, nem deixa vazio à direita ou
 * embaixo quando é maior que a janela. Papel menor que a janela fica no alto, no meio da largura.
 */
export function limitar(vista: Vista, janela: Tamanho, proporcao: number): Vista {
  const altura = vista.largura * proporcao
  const x = vista.largura <= janela.largura ? (janela.largura - vista.largura) / 2 : Math.min(0, Math.max(janela.largura - vista.largura, vista.x))
  const y = altura <= janela.altura ? 0 : Math.min(0, Math.max(janela.altura - altura, vista.y))
  return { largura: vista.largura, x, y }
}

/** Muda o tamanho mantendo parado o ponto da janela em `centro` (o meio, a pinça, o ponteiro). */
export function mudarTamanho(
  vista: Vista,
  novaLargura: number,
  centro: { x: number; y: number },
  janela: Tamanho,
  proporcao: number,
  limites: { min: number; max: number },
): Vista {
  const largura = Math.min(limites.max, Math.max(limites.min, novaLargura))
  const fator = largura / vista.largura
  const x = centro.x - (centro.x - vista.x) * fator
  const y = centro.y - (centro.y - vista.y) * fator
  return limitar({ largura, x, y }, janela, proporcao)
}

/** Anda com o papel (arrastar, rolar, setas). */
export function andar(vista: Vista, dx: number, dy: number, janela: Tamanho, proporcao: number): Vista {
  return limitar({ largura: vista.largura, x: vista.x + dx, y: vista.y + dy }, janela, proporcao)
}

/**
 * Como o papel abre. No computador, a página inteira na largura da janela, do alto: todas as colunas do laudo à
 * vista, e a pessoa chega perto onde precisar. No telefone, em tamanho de leitura, no alto à esquerda (ali a página
 * inteira na largura da tela fica pequena demais para ler).
 */
export function vistaInicial(janela: Tamanho, proporcao: number, leitura: number, arranjo: 'computador' | 'telefone' = 'computador'): Vista {
  const largura = arranjo === 'computador' && janela.largura > 0 ? janela.largura : leitura
  return limitar({ largura, x: 0, y: 0 }, janela, proporcao)
}

/** O papel está na largura da janela (o jeito como o visor abre no computador). */
export function naLarguraDaJanela(vista: Vista, janela: Tamanho): boolean {
  return janela.largura > 0 && Math.abs(vista.largura - janela.largura) < 1
}
