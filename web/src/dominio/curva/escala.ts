// Matemática dos gráficos de exame, sem React e sem CSS. As contas são as da maquete aprovada
// (maquetes/40-exames.html, gerada por maquetes/geradores/gerar-40-exames.py). Quem desenha decide tamanho e
// estilo; aqui ficam só as contas.
//
// Regras:
// - O eixo de valor vem só dos valores do exame: de um quarto abaixo do menor a um quarto acima do maior, a mesma
//   regra em todo exame, dita na tela. Referência do laudo nunca entra na conta, por isso nenhuma função daqui
//   recebe referência.
// - O eixo não é arredondado nem esticado para dramatizar: as marcas da régua ficam dentro dele.
// - Valores iguais não geram eixo de tamanho zero: ficam no meio, com metade do valor de altura.
// - Um ponto só não gera linha. A linha liga os pontos com trechos retos, sem suavização (o gráfico não inventa
//   valor entre dois resultados), e para antes de tocar em cada ponto, como o fio.
import { scaleLinear, scaleTime, type ScaleLinear, type ScaleTime } from 'd3-scale'
import { curveLinear, line } from 'd3-shape'

/** Um dia em milissegundos. */
export const DIA = 86_400_000

/** A parte do valor que sobra abaixo do menor e acima do maior. */
export const QUARTO = 0.25

/** Folga do eixo do tempo, para o primeiro e o último ponto não encostarem na borda. */
export const FOLGA_DE_TEMPO_EM_DIAS = 20

/** Raio do alvo de toque em volta de cada ponto: 44 px de diâmetro. */
export const RAIO_DO_ALVO = 22

/** Quantas marcas a régua de valor tem, no máximo. */
export const MARCAS_DA_REGUA = 4

/** Intervalo em pixels: [onde começa, onde termina]. No eixo de valor, [base, topo]. */
export type Faixa = readonly [number, number]

export interface Posicao {
  x: number
  y: number
}

export interface AlvoDeToque extends Posicao {
  raio: number
  /** Borda esquerda da faixa horizontal que só este ponto ocupa. */
  esquerda: number
  /** Borda direita da faixa horizontal que só este ponto ocupa. */
  direita: number
}

/**
 * Domínio do eixo de valor, só com os valores do exame: um quarto abaixo do menor e um quarto acima do maior
 * (com valores positivos, de 0,75 do menor a 1,25 do maior). Tudo zero abre um eixo de 0 a 1.
 * Ignora valor que não é número finito. Devolve null quando não sobra nenhum.
 */
export function dominioDeValor(valores: readonly number[]): [number, number] | null {
  const finitos = valores.filter(Number.isFinite)
  if (finitos.length === 0) return null
  const menor = Math.min(...finitos)
  const maior = Math.max(...finitos)
  const inicio = menor - Math.abs(menor) * QUARTO
  const fim = maior + Math.abs(maior) * QUARTO
  return fim > inicio ? [inicio, fim] : [inicio, inicio + 1]
}

/**
 * Escala do eixo de valor. `faixa` é [base, topo] em pixels: no SVG a base tem o número maior, e o maior valor
 * fica no topo. O domínio é o da regra, sem arredondar para marcas redondas.
 */
export function escalaDeValor(valores: readonly number[], faixa: Faixa): ScaleLinear<number, number> | null {
  const dominio = dominioDeValor(valores)
  if (!dominio) return null
  return scaleLinear().domain(dominio).range([faixa[0], faixa[1]])
}

/**
 * Marcas da régua de valor: números redondos (1, 2 ou 5 vezes uma potência de 10) dentro do eixo, de 2 a `maximo`.
 * Só marcam a régua: nenhuma vira linha de grade.
 */
export function marcasDaRegua([inicio, fim]: readonly [number, number], maximo = MARCAS_DA_REGUA): number[] {
  for (let expoente = -3; expoente < 8; expoente++) {
    for (const multiplo of [1, 2, 5]) {
      const passo = multiplo * 10 ** expoente
      const primeira = Math.ceil(inicio / passo - 1e-9)
      const ultima = Math.floor(fim / passo + 1e-9)
      const quantas = ultima - primeira + 1
      if (quantas >= 2 && quantas <= maximo) {
        return Array.from({ length: quantas }, (_, i) => Number(((primeira + i) * passo).toFixed(6)))
      }
    }
  }
  return [inicio, fim]
}

/**
 * Domínio do eixo do tempo: do instante mais antigo ao mais recente, com `folgaEmDias` de cada lado.
 * Se todos os instantes forem o mesmo e não houver folga, abre um dia de cada lado, para o domínio
 * nunca ter tamanho zero. Devolve null quando não há instante válido.
 */
export function dominioDeTempo(instantes: readonly Date[], folgaEmDias = 0): [Date, Date] | null {
  const tempos = instantes.map((d) => d.getTime()).filter(Number.isFinite)
  if (tempos.length === 0) return null
  const folga = Math.max(folgaEmDias, 0) * DIA
  let inicio = Math.min(...tempos) - folga
  let fim = Math.max(...tempos) + folga
  if (inicio === fim) {
    inicio -= DIA
    fim += DIA
  }
  return [new Date(inicio), new Date(fim)]
}

/** Escala do eixo do tempo. A lista e o gráfico aberto usam o mesmo domínio: a mesma data cai no mesmo x. */
export function escalaDeTempo(dominio: readonly [Date, Date], faixa: Faixa): ScaleTime<number, number> {
  return scaleTime().domain([dominio[0], dominio[1]]).range([faixa[0], faixa[1]])
}

/**
 * O 1º de janeiro de cada ano que começa dentro do domínio, para marcar a virada do ano. Ao meio-dia, como as
 * datas de coleta (formatar.paraData), para a virada cair no x do dia.
 */
export function viradasDeAno([inicio, fim]: readonly [Date, Date]): Date[] {
  const viradas: Date[] = []
  for (let ano = inicio.getFullYear() + 1; ano <= fim.getFullYear(); ano++) {
    const virada = new Date(ano, 0, 1, 12)
    if (virada.getTime() <= fim.getTime()) viradas.push(virada)
  }
  return viradas
}

function finita(p: Posicao): boolean {
  return Number.isFinite(p.x) && Number.isFinite(p.y)
}

/**
 * Atributo `d` de um caminho reto pelos pontos, na ordem recebida.
 * Devolve null com menos de dois pontos válidos: um ponto só não vira linha.
 * Posição que não é número finito abre um vão, em vez de virar "NaN" no caminho.
 */
export function caminho(posicoes: readonly Posicao[]): string | null {
  if (posicoes.filter(finita).length < 2) return null
  return line<Posicao>()
    .defined(finita)
    .x((p) => p.x)
    .y((p) => p.y)
    .curve(curveLinear)(posicoes)
}

/**
 * O trecho da linha entre dois pontos, parando `folgaA` antes do primeiro e `folgaB` antes do segundo, como o fio
 * para antes de cada ponto. Devolve null quando os pontos estão perto demais para sobrar trecho.
 */
export function trecho(a: Posicao, b: Posicao, folgaA: number, folgaB: number): string | null {
  const dx = b.x - a.x
  const dy = b.y - a.y
  const comprimento = Math.hypot(dx, dy)
  if (!Number.isFinite(comprimento) || comprimento <= folgaA + folgaB) return null
  const ux = dx / comprimento
  const uy = dy / comprimento
  return caminho([
    { x: a.x + ux * folgaA, y: a.y + uy * folgaA },
    { x: b.x - ux * folgaB, y: b.y - uy * folgaB },
  ])
}

/**
 * Alvo de toque de cada ponto, na mesma ordem recebida.
 * Cada ponto tem um círculo de `raio` e uma faixa horizontal exclusiva: quando dois pontos estão a menos de dois
 * raios um do outro, a divisa fica no meio do caminho entre eles, e nenhum alvo cobre o do vizinho. Pontos no
 * mesmo x dividem o espaço: o primeiro fica com a metade da esquerda, o seguinte com a da direita.
 */
export function alvosDeToque(posicoes: readonly Posicao[], raio = RAIO_DO_ALVO): AlvoDeToque[] {
  const ordem = posicoes.map((_, i) => i).sort((a, b) => posicoes[a]!.x - posicoes[b]!.x || a - b)
  const alvos: AlvoDeToque[] = new Array(posicoes.length)
  ordem.forEach((indice, k) => {
    const { x, y } = posicoes[indice]!
    const anterior = k > 0 ? posicoes[ordem[k - 1]!]! : null
    const seguinte = k < ordem.length - 1 ? posicoes[ordem[k + 1]!]! : null
    const esquerda = anterior ? Math.max(x - raio, (anterior.x + x) / 2) : x - raio
    const direita = seguinte ? Math.min(x + raio, (x + seguinte.x) / 2) : x + raio
    alvos[indice] = { x, y, raio, esquerda, direita }
  })
  return alvos
}
