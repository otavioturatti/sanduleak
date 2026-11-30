// O desenho dos gráficos de Exames em números: onde fica cada ponto, trecho, rótulo, data, marca de ano e marca da
// régua, no gráfico pequeno de cada linha da lista e no gráfico aberto. As medidas são as da maquete
// (maquetes/40-exames.html; contas em maquetes/geradores/gerar-40-exames.py). O x é sempre o x da tela: o svg de
// cada gráfico começa na borda esquerda dela, e assim a mesma data cai no mesmo x na lista e no gráfico aberto.
// Sem React e sem CSS.
import type { Arranjo } from '../../estilo/arranjo.ts'
import { paraData } from '../formatar.ts'
import {
  alvosDeToque,
  dominioDeTempo,
  escalaDeTempo,
  escalaDeValor,
  FOLGA_DE_TEMPO_EM_DIAS,
  marcasDaRegua,
  trecho,
  viradasDeAno,
  type AlvoDeToque,
  type Posicao,
} from './escala.ts'

export interface ValorNoTempo {
  /** AAAA-MM-DD. */
  dataColeta: string
  valor: number
}

export type Ancora = 'start' | 'middle' | 'end'

/** Um texto do desenho: o x e o y da linha de base, como no `<text>` do SVG. */
export interface Rotulo {
  x: number
  y: number
  ancora: Ancora
  texto: string
}

/**
 * A faixa do tempo na tela. Computador: de 184 a 224 da direita (de 184 a 1216 em 1440); a coluna do último valor
 * e a régua ficam depois dela. Telefone: de 56 a 72 da direita (de 56 a 318 em 390).
 */
export function faixaDoTempo(largura: number, arranjo: Arranjo): [number, number] {
  return arranjo === 'telefone' ? [56, Math.max(largura - 72, 57)] : [184, Math.max(largura - 224, 185)]
}

export interface TempoDosExames {
  dominio: [Date, Date]
  /** O x de uma data AAAA-MM-DD. */
  x: (dataColeta: string) => number
  /** O x de um instante (as viradas de ano). */
  xDoInstante: (instante: Date) => number
}

/**
 * O tempo comum a todos os gráficos: do primeiro ao último valor, com 20 dias de folga de cada lado.
 * Nulo sem nenhuma data.
 */
export function tempoDosExames(datas: readonly string[], largura: number, arranjo: Arranjo): TempoDosExames | null {
  const dominio = dominioDeTempo(datas.map(paraData), FOLGA_DE_TEMPO_EM_DIAS)
  if (!dominio) return null
  const escala = escalaDeTempo(dominio, faixaDoTempo(largura, arranjo))
  return { dominio, x: (data) => escala(paraData(data)), xDoInstante: (instante) => escala(instante) }
}

// ---------------------------------------------------------------------------------------------
// Largura de texto: uma estimativa, para um rótulo não cair em cima de outro
// ---------------------------------------------------------------------------------------------

/** Largura aproximada de um texto em Inter ou Redonda, em px, pela forma de cada letra. */
function larguraDoTexto(texto: string, letra: number): number {
  let ems = 0
  for (const c of texto) {
    if (/\d/.test(c)) ems += 0.6
    else if (c === ',' || c === '.' || c === ' ') ems += 0.3
    else if (c === '/' || c === '(' || c === ')') ems += 0.38
    else if (c === '%') ems += 0.8
    else if (c !== c.toLowerCase()) ems += 0.68
    else ems += 0.55
  }
  return ems * letra
}

interface Caixa {
  esquerda: number
  direita: number
  topo: number
  base: number
}

function caixaDo(rotulo: Rotulo, letra: number): Caixa {
  const largura = larguraDoTexto(rotulo.texto, letra)
  const esquerda = rotulo.ancora === 'start' ? rotulo.x : rotulo.ancora === 'end' ? rotulo.x - largura : rotulo.x - largura / 2
  return { esquerda, direita: esquerda + largura, topo: rotulo.y - letra * 0.78, base: rotulo.y + letra * 0.22 }
}

function cruzam(a: Caixa, b: Caixa, folga: number): boolean {
  return a.esquerda < b.direita + folga && b.esquerda < a.direita + folga && a.topo < b.base + folga && b.topo < a.base + folga
}

// ---------------------------------------------------------------------------------------------
// Marcas de ano no eixo do tempo da lista
// ---------------------------------------------------------------------------------------------

export interface MarcaDeAno {
  ano: number
  /** O x do começo do tempo (o primeiro ano) ou da virada. */
  x: number
  /** Virada de ano: um tique encosta no fio e um traço de 1 px desce pelas linhas. O primeiro ano não tem. */
  virada: boolean
  /** O ano escrito acima do fio. Nulo quando não cabe sem cair em cima do vizinho. */
  rotulo: Rotulo | null
}

const LETRA_DO_ANO: Record<Arranjo, number> = { computador: 15, telefone: 14 }

/**
 * O ano do começo do tempo, escrito no começo da faixa, e cada virada de ano, com o ano escrito logo depois do
 * tique (8 px no computador, 6 no telefone). `yDoTexto` é a linha de base dos anos. Quando dois anos não cabem
 * lado a lado, fica o mais recente.
 */
export function marcasDeAno(tempo: TempoDosExames, arranjo: Arranjo, yDoTexto: number): MarcaDeAno[] {
  const letra = LETRA_DO_ANO[arranjo]
  const depois = arranjo === 'telefone' ? 6 : 8
  const inicio = tempo.xDoInstante(tempo.dominio[0])
  const marcas: MarcaDeAno[] = [
    { ano: tempo.dominio[0].getFullYear(), x: inicio, virada: false, rotulo: null },
    ...viradasDeAno(tempo.dominio).map((virada) => ({
      ano: virada.getFullYear(),
      x: tempo.xDoInstante(virada),
      virada: true,
      rotulo: null,
    })),
  ]
  let limite = Number.POSITIVE_INFINITY
  for (let i = marcas.length - 1; i >= 0; i--) {
    const marca = marcas[i]!
    const x = marca.virada ? marca.x + depois : marca.x
    const texto = String(marca.ano)
    if (x + larguraDoTexto(texto, letra) + 8 <= limite) {
      marca.rotulo = { x, y: yDoTexto, ancora: 'start', texto }
      limite = marca.virada ? marca.x : x
    }
  }
  return marcas
}

// ---------------------------------------------------------------------------------------------
// Rótulo em cima ou embaixo, para não cair na linha
// ---------------------------------------------------------------------------------------------

/** O valor fica escrito em cima do ponto (true) ou embaixo, para o texto não cair em cima da linha. */
export function rotuloEmCima(valores: readonly number[], i: number): boolean {
  const v = valores[i]!
  if (valores.length === 1) return true
  if (i === 0) return v >= valores[1]!
  if (i === valores.length - 1) return v >= valores[i - 1]!
  return v >= (valores[i - 1]! + valores[i + 1]!) / 2
}

/**
 * Quem escreve o valor quando vários pontos caem no mesmo lugar com o mesmo número (duas coletas do mesmo dia com o
 * mesmo valor, ou o mesmo laudo enviado duas vezes): um só, para o número não sair repetido em volta de um ponto. É
 * o escolhido, se estiver no grupo; senão, o primeiro. Devolve, para cada ponto, se ele escreve.
 */
export function quemEscreveOValor(pontos: readonly { x: number; texto: string }[], escolhido: number | null = null): boolean[] {
  const dono = new Map<string, number>()
  pontos.forEach((p, i) => {
    const chave = `${p.x}|${p.texto}`
    if (!dono.has(chave) || i === escolhido) dono.set(chave, i)
  })
  return pontos.map((p, i) => dono.get(`${p.x}|${p.texto}`) === i)
}

// ---------------------------------------------------------------------------------------------
// O gráfico pequeno da lista
// ---------------------------------------------------------------------------------------------

/**
 * Medidas do gráfico pequeno, no y da linha da lista (linha de 100 px): os valores vão de `y0` (o maior) a `y1`
 * (o menor). O primeiro valor fica escrito à esquerda do ponto, `esquerda` px antes; os do meio, `acima` px acima
 * ou `abaixo` px abaixo; o último não, porque está na coluna do último valor.
 */
export const PEQUENO = {
  computador: { y0: 48, y1: 84, esquerda: 12, acima: 10, abaixo: 21, raio: 5, letra: 15, folga: 10 },
  telefone: { y0: 50, y1: 82, esquerda: 9, acima: 9, abaixo: 19, raio: 5, letra: 14, folga: 10 },
} as const

export interface PontoDoDesenho extends Posicao {
  valor: number
  dataColeta: string
}

export interface DesenhoPequeno {
  pontos: PontoDoDesenho[]
  trechos: string[]
  rotulos: Rotulo[]
  dominio: [number, number]
}

export function desenharPequeno(
  valores: readonly ValorNoTempo[],
  tempo: TempoDosExames,
  arranjo: Arranjo,
  formatar: (valor: number) => string,
): DesenhoPequeno | null {
  const m = PEQUENO[arranjo]
  const y = escalaDeValor(
    valores.map((v) => v.valor),
    [m.y1, m.y0],
  )
  if (!y || valores.length === 0) return null
  const pontos = valores.map((v) => ({ x: tempo.x(v.dataColeta), y: y(v.valor), valor: v.valor, dataColeta: v.dataColeta }))
  const trechos: string[] = []
  for (let i = 0; i < pontos.length - 1; i++) {
    const d = trecho(pontos[i]!, pontos[i + 1]!, m.folga, m.folga)
    if (d) trechos.push(d)
  }
  const numeros = valores.map((v) => v.valor)
  const rotulos: Rotulo[] = []
  const ocupadas: Caixa[] = []
  const escreve = quemEscreveOValor(pontos.map((p) => ({ x: p.x, texto: formatar(p.valor) })))
  pontos.forEach((p, i) => {
    if (i === pontos.length - 1 && pontos.length > 1) return
    if (!escreve[i]) return
    const texto = formatar(p.valor)
    const rotulo: Rotulo =
      i === 0
        ? { x: p.x - m.esquerda, y: p.y + 5, ancora: 'end', texto }
        : { x: p.x, y: rotuloEmCima(numeros, i) ? p.y - m.acima : p.y + m.abaixo, ancora: 'middle', texto }
    const caixa = caixaDo(rotulo, m.letra)
    if (ocupadas.some((c) => cruzam(c, caixa, 3))) return
    ocupadas.push(caixa)
    rotulos.push(rotulo)
  })
  return { pontos, trechos, rotulos, dominio: y.domain() as [number, number] }
}

// ---------------------------------------------------------------------------------------------
// O gráfico aberto
// ---------------------------------------------------------------------------------------------

/**
 * Medidas do gráfico aberto, no y do svg: os valores vão de `y0` (o maior) a `y1` (o menor), 320 px no computador
 * e 180 no telefone; o fio vira o eixo do tempo em `ye`, e as datas penduram nele. A régua fica `regua` px depois
 * do fim do tempo.
 */
export interface MedidasDoGrande {
  altura: number
  y0: number
  y1: number
  ye: number
  raio: number
  letraDoValor: number
  letraDaData: number
  regua: number
  comLaboratorio: boolean
}

export const GRANDE: Readonly<Record<Arranjo, Readonly<MedidasDoGrande>>> = {
  computador: { altura: 470, y0: 52, y1: 372, ye: 402, raio: 6, letraDoValor: 26, letraDaData: 14, regua: 34, comLaboratorio: true },
  telefone: { altura: 286, y0: 40, y1: 220, ye: 246, raio: 6, letraDoValor: 22, letraDaData: 14, regua: 30, comLaboratorio: false },
}

/** O traço do gráfico aberto no computador (de y0 a y1) vai de 160 a 320 px, conforme a janela. */
export const TRACO_DO_GRANDE = { minimo: 160, maximo: 320 } as const

/**
 * O gráfico aberto com outro traço (a distância entre o maior e o menor valor), para o eixo do tempo e as datas
 * caberem na janela baixa do computador. A regra da escala não muda; as margens, o eixo e as datas também não.
 */
export function medidasDoGrande(arranjo: Arranjo, traco?: number): Readonly<MedidasDoGrande> {
  const m = GRANDE[arranjo]
  if (traco === undefined) return m
  const limitado = Math.round(Math.min(TRACO_DO_GRANDE.maximo, Math.max(TRACO_DO_GRANDE.minimo, traco)))
  const y1 = m.y0 + limitado
  return { ...m, y1, ye: y1 + (m.ye - m.y1), altura: y1 + (m.altura - m.y1) }
}

/** O ponto escolhido: anel de 13 px e ponto de 8; a linha para 18 px antes dele (12 nos outros). */
export const ESCOLHIDO = { anel: 13, raio: 8, folga: 18 } as const
const FOLGA_DO_TRECHO = 12

export interface ValorDoGrafico extends ValorNoTempo {
  /** O texto curto do laboratório, embaixo da data (só no computador). */
  laboratorio: string | null
}

export interface PontoDoGrafico extends PontoDoDesenho {
  indice: number
  escolhido: boolean
  /** O valor escrito ao lado. Nulo só quando não cabe em lado nenhum sem cobrir outro (a tabela tem todos). */
  rotulo: Rotulo | null
  alvo: AlvoDeToque
}

export interface DataNoEixo {
  x: number
  /** O tique de 7 px pendurado no fio. */
  tique: string
  /** A data escrita. Nula quando cairia em cima da vizinha (a tabela tem todas). */
  data: Rotulo | null
  laboratorio: Rotulo | null
}

export interface MarcaDaRegua {
  valor: number
  y: number
  tique: string
  rotulo: Rotulo
}

export interface DesenhoGrande {
  dominio: [number, number]
  pontos: PontoDoGrafico[]
  trechos: string[]
  datas: DataNoEixo[]
  regua: MarcaDaRegua[]
  /** "em %", acima da marca mais alta da régua. */
  unidade: Rotulo | null
}

export interface PedidoDoGrafico {
  valores: readonly ValorDoGrafico[]
  tempo: TempoDosExames
  largura: number
  arranjo: Arranjo
  escolhido: number | null
  formatar: (valor: number) => string
  /** O texto de cada marca da régua. */
  formatarMarca: (valor: number) => string
  unidade: string | null
  /** O valor do ponto escolhido fica embaixo dele (o balão em cima) ou em cima (o balão embaixo). Padrão: embaixo. */
  rotuloDoEscolhido?: 'cima' | 'baixo'
  /** As medidas do desenho, quando o traço muda com a janela (medidasDoGrande). Padrão: GRANDE do arranjo. */
  medidas?: Readonly<MedidasDoGrande>
}

const LETRA_DA_REGUA = 14

function dataCurtaDoIso(iso: string): string {
  const [ano, mes, dia] = iso.slice(0, 10).split('-')
  return `${dia}/${mes}/${ano}`
}

/**
 * Escolhe quais textos de uma fileira ficam: o mais recente sempre fica, e daí para trás fica cada um que não
 * cai em cima do que já ficou.
 */
function semSobrepor(caixas: readonly (Caixa | null)[], folga: number): boolean[] {
  const fica = caixas.map(() => false)
  let ultima: Caixa | null = null
  for (let i = caixas.length - 1; i >= 0; i--) {
    const caixa = caixas[i]
    if (!caixa) continue
    if (ultima && cruzam(caixa, ultima, folga)) continue
    fica[i] = true
    ultima = caixa
  }
  return fica
}

export function desenharGrande(pedido: PedidoDoGrafico): DesenhoGrande | null {
  const { valores, tempo, largura, arranjo, escolhido, formatar, formatarMarca, unidade, rotuloDoEscolhido = 'baixo' } = pedido
  const m = pedido.medidas ?? GRANDE[arranjo]
  const numeros = valores.map((v) => v.valor)
  const y = escalaDeValor(numeros, [m.y1, m.y0])
  if (!y || valores.length === 0) return null
  const dominio = y.domain() as [number, number]
  const posicoes = valores.map((v) => ({ x: tempo.x(v.dataColeta), y: y(v.valor) }))
  const alvos = alvosDeToque(posicoes)

  // A linha: o mesmo traço do fio, parando antes de cada ponto (mais longe do escolhido, que tem o anel).
  const folga = (i: number) => (i === escolhido ? ESCOLHIDO.folga : FOLGA_DO_TRECHO)
  const trechos: string[] = []
  for (let i = 0; i < posicoes.length - 1; i++) {
    const d = trecho(posicoes[i]!, posicoes[i + 1]!, folga(i), folga(i + 1))
    if (d) trechos.push(d)
  }

  // O valor escrito em cada ponto: em cima ou embaixo para não cair na linha; o do escolhido do lado oposto ao do
  // balão. Se cair em cima de outro valor, tenta o outro lado.
  const ocupadas: Caixa[] = []
  const escreve = quemEscreveOValor(valores.map((v, i) => ({ x: posicoes[i]!.x, texto: formatar(v.valor) })), escolhido)
  const pontos: PontoDoGrafico[] = valores.map((v, i) => {
    const p = posicoes[i]!
    const eleito = i === escolhido
    const raio = eleito ? ESCOLHIDO.anel : m.raio
    const emCima = { x: p.x, y: p.y - (raio + 10), ancora: 'middle' as const, texto: formatar(v.valor) }
    const embaixo = { x: p.x, y: p.y + (raio + 30), ancora: 'middle' as const, texto: formatar(v.valor) }
    const opcoes = eleito ? [rotuloDoEscolhido === 'cima' ? emCima : embaixo] : rotuloEmCima(numeros, i) ? [emCima, embaixo] : [embaixo, emCima]
    let rotulo: Rotulo | null = null
    for (const opcao of escreve[i] ? opcoes : []) {
      const caixa = caixaDo(opcao, m.letraDoValor)
      if (ocupadas.some((c) => cruzam(c, caixa, 4))) continue
      ocupadas.push(caixa)
      rotulo = opcao
      break
    }
    return { ...p, indice: i, valor: v.valor, dataColeta: v.dataColeta, escolhido: eleito, rotulo, alvo: alvos[i]! }
  })

  // As datas penduradas no fio, com o laboratório embaixo (computador). Data que cairia em cima da vizinha
  // some com o laboratório dela; o tique fica.
  const rotulosDeData = valores.map((v, i) => ({ x: posicoes[i]!.x, y: m.ye + 28, ancora: 'middle' as const, texto: dataCurtaDoIso(v.dataColeta) }))
  const rotulosDeLaboratorio = valores.map((v, i) =>
    m.comLaboratorio && v.laboratorio ? { x: posicoes[i]!.x, y: m.ye + 47, ancora: 'middle' as const, texto: v.laboratorio } : null,
  )
  const ficaData = semSobrepor(
    rotulosDeData.map((r, i) => {
      const caixa = caixaDo(r, m.letraDaData)
      const lab = rotulosDeLaboratorio[i]
      if (!lab) return caixa
      const doLab = caixaDo(lab, 13)
      return { ...caixa, esquerda: Math.min(caixa.esquerda, doLab.esquerda), direita: Math.max(caixa.direita, doLab.direita) }
    }),
    10,
  )
  const datas: DataNoEixo[] = rotulosDeData.map((r, i) => ({
    x: r.x,
    tique: `M${r.x} ${m.ye + 2}v7`,
    data: ficaData[i] ? r : null,
    laboratorio: ficaData[i] ? (rotulosDeLaboratorio[i] ?? null) : null,
  }))

  // A régua de valor, à direita, sem linha de grade. No telefone estreito, os números encostam na borda direita, com a
  // margem de 16 px do resto da tela.
  const xDaRegua = faixaDoTempo(largura, arranjo)[1] + m.regua
  const marcas = marcasDaRegua(dominio)
  const textos = marcas.map(formatarMarca)
  const maisLarga = Math.max(...textos.map((t) => larguraDoTexto(t, LETRA_DA_REGUA)))
  const borda = largura - (arranjo === 'telefone' ? 16 : 10)
  const encosta = xDaRegua - 2 + maisLarga > borda
  const regua: MarcaDaRegua[] = marcas.map((valor, i) => {
    const yDaMarca = y(valor)
    // O tique para 9 px antes do número (a estimativa da largura erra por pouco), para não ler como sinal de menos.
    const tiqueEm = encosta ? borda - maisLarga - 16 : xDaRegua - 16
    return {
      valor,
      y: yDaMarca,
      tique: `M${tiqueEm} ${yDaMarca}h7`,
      rotulo: encosta
        ? { x: borda, y: yDaMarca + 5, ancora: 'end', texto: textos[i]! }
        : { x: xDaRegua - 2, y: yDaMarca + 5, ancora: 'start', texto: textos[i]! },
    }
  })
  let rotuloDaUnidade: Rotulo | null = null
  const topo = regua[regua.length - 1]
  if (unidade && topo) {
    const texto = `em ${unidade}`
    const cabe = xDaRegua - 2 + larguraDoTexto(texto, LETRA_DA_REGUA) <= borda
    rotuloDaUnidade = cabe
      ? { x: xDaRegua - 2, y: topo.y - 22, ancora: 'start', texto }
      : { x: borda, y: topo.y - 22, ancora: 'end', texto }
  }

  return { dominio, pontos, trechos, datas, regua, unidade: rotuloDaUnidade }
}

// ---------------------------------------------------------------------------------------------
// O balão do valor escolhido (computador)
// ---------------------------------------------------------------------------------------------

export interface LugarDoBalao {
  /** Borda esquerda, no x da tela. */
  esquerda: number
  /** Acima do ponto (o caso comum) ou abaixo, quando em cima não cabe sem cobrir o topo escuro. */
  lado: 'acima' | 'abaixo'
  /** Acima: o pé do balão. Abaixo: o alto dele. No y do svg. */
  y: number
  /** O traço de 1 px que prende o balão ao ponto: de onde a onde, no y do svg. */
  ligacao: readonly [number, number]
}

/** O pé mais alto que o balão pode ter entre `esquerda` e `direita` sem cobrir a linha nem o valor de outro ponto. */
function peAcimaDaLinha(ponto: Posicao, linha: readonly Posicao[], esquerda: number, direita: number): number {
  const ehOEscolhido = (p: Posicao) => p.x === ponto.x && p.y === ponto.y
  let pe = ponto.y - 28
  for (let i = 0; i < linha.length - 1; i++) {
    const a = linha[i]!
    const b = linha[i + 1]!
    if (a.x === b.x) continue
    // Perto do ponto escolhido a linha já parou antes do anel: só conta o trecho desenhado.
    let de = Math.min(a.x, b.x)
    let ate = Math.max(a.x, b.x)
    for (const ponta of [a, b]) {
      if (!ehOEscolhido(ponta)) continue
      if (ponta.x === de) de += ESCOLHIDO.folga
      else ate -= ESCOLHIDO.folga
    }
    de = Math.max(de, esquerda)
    ate = Math.min(ate, direita)
    if (de > ate) continue
    // Trecho reto: a parte mais alta embaixo do balão está numa das pontas do intervalo.
    for (const x of [de, ate]) pe = Math.min(pe, a.y + ((x - a.x) / (b.x - a.x)) * (b.y - a.y) - 10)
  }
  // Outro ponto embaixo do balão, ou com o valor escrito entrando nele: o pé fica acima desse valor.
  for (const outro of linha) {
    if (!ehOEscolhido(outro) && outro.x >= esquerda - 32 && outro.x <= direita + 32) pe = Math.min(pe, outro.y - 16 - 26)
  }
  return pe
}

/**
 * Onde o balão fica: acima da linha, preso ao ponto. Abre para a esquerda, com o canto direito 28 px depois do
 * ponto, quando cabe; senão abre para a direita, começando 24 px antes do ponto (maquete: ponto-c e
 * ponto-familia-c). O pé fica 28 px acima do ponto e acima da linha e dos valores que passam embaixo dele. Se o alto
 * passaria de `topoMinimo`, tenta o balão encostado na borda; se ainda não couber, ele desce para baixo do ponto (e
 * o valor do ponto vai para cima dele).
 */
export function lugarDoBalao(pedido: {
  ponto: Posicao
  /** Os pontos do gráfico, em ordem, para o balão não cobrir a linha. */
  linha: readonly Posicao[]
  larguraDoBalao: number
  alturaDoBalao: number
  minimo: number
  maximo: number
  topoMinimo: number
}): LugarDoBalao {
  const { ponto, linha, larguraDoBalao: largura, alturaDoBalao, minimo, maximo, topoMinimo } = pedido
  const encaixar = (e: number) => Math.max(minimo, Math.min(e, maximo - largura))
  const paraAEsquerda = ponto.x + 28 - largura
  const paraADireita = ponto.x - 24
  const candidatos: number[] = []
  if (paraAEsquerda >= minimo) candidatos.push(paraAEsquerda)
  if (paraADireita + largura <= maximo) candidatos.push(paraADireita)
  for (const e of [encaixar(paraAEsquerda), encaixar(paraADireita), encaixar(ponto.x - largura / 2)]) {
    // O ponto fica sempre embaixo do balão, para o traço que os prende ser reto.
    if (!candidatos.includes(e) && ponto.x >= e + 20 && ponto.x <= e + largura - 20) candidatos.push(e)
  }
  const anel = ESCOLHIDO.anel + 2
  for (const esquerda of candidatos) {
    const pe = peAcimaDaLinha(ponto, linha, esquerda, esquerda + largura)
    if (pe - alturaDoBalao >= topoMinimo) return { esquerda, lado: 'acima', y: pe, ligacao: [pe, ponto.y - anel] }
  }
  const alto = ponto.y + 28
  return { esquerda: candidatos[0] ?? encaixar(paraADireita), lado: 'abaixo', y: alto, ligacao: [ponto.y + anel, alto] }
}

// ---------------------------------------------------------------------------------------------
// O resumo ao passar o mouse num ponto (computador)
// ---------------------------------------------------------------------------------------------

export interface LugarDoResumo {
  /** O canto de cima à esquerda do resumo, no x da tela e no y do svg. */
  esquerda: number
  topo: number
}

/**
 * Onde fica o resumo curto de um ponto (data, valor, laboratório): ao lado do ponto, sem cobrir o valor escrito de
 * outro ponto nem outro ponto. Tenta à direita, à esquerda, em cima e embaixo, cada um em três alturas ou
 * deslocamentos; fica no primeiro que não cobre nada e cabe entre `minimo` e `maximo` na largura e entre `topoMinimo`
 * e `base` na altura. Se nenhum servir, aceita cobrir o valor do próprio ponto; e, no fim, o primeiro que cabe.
 */
export function lugarDoResumo(pedido: {
  ponto: PontoDoGrafico
  pontos: readonly PontoDoGrafico[]
  larguraDoResumo: number
  alturaDoResumo: number
  minimo: number
  maximo: number
  topoMinimo: number
  base: number
  letraDoValor: number
}): LugarDoResumo {
  const { ponto, pontos, larguraDoResumo: w, alturaDoResumo: h, minimo, maximo, topoMinimo, base, letraDoValor } = pedido
  const vao = 16
  const candidatos: LugarDoResumo[] = []
  for (const topo of [ponto.y - h / 2, ponto.y - h + 10, ponto.y - 10]) {
    candidatos.push({ esquerda: ponto.x + vao, topo })
    candidatos.push({ esquerda: ponto.x - vao - w, topo })
  }
  for (const esquerda of [ponto.x - w / 2, ponto.x - w + 24, ponto.x - 24]) {
    candidatos.push({ esquerda, topo: ponto.y - vao - h })
    candidatos.push({ esquerda, topo: ponto.y + vao })
  }
  const cabe = (c: LugarDoResumo) => c.esquerda >= minimo && c.esquerda + w <= maximo && c.topo >= topoMinimo && c.topo + h <= base
  const caixaDe = (c: LugarDoResumo): Caixa => ({ esquerda: c.esquerda, direita: c.esquerda + w, topo: c.topo, base: c.topo + h })
  const dosPontos = pontos.map((p) => ({ esquerda: p.x - 10, direita: p.x + 10, topo: p.y - 10, base: p.y + 10 }))
  const valoresDosOutros = pontos.flatMap((p) => (p !== ponto && p.rotulo ? [caixaDo(p.rotulo, letraDoValor)] : []))
  const valorDele = ponto.rotulo ? [caixaDo(ponto.rotulo, letraDoValor)] : []
  const livre = (c: LugarDoResumo, obstaculos: readonly Caixa[]) => !obstaculos.some((o) => cruzam(caixaDe(c), o, 4))
  const semNada = candidatos.find((c) => cabe(c) && livre(c, [...dosPontos, ...valoresDosOutros, ...valorDele]))
  const semOsOutros = candidatos.find((c) => cabe(c) && livre(c, [...dosPontos, ...valoresDosOutros]))
  return semNada ?? semOsOutros ?? candidatos.find(cabe) ?? candidatos[0]!
}

// ---------------------------------------------------------------------------------------------
// O fio de entrada que vira o eixo do tempo
// ---------------------------------------------------------------------------------------------

/**
 * O fio desce da ponta da pipa pela margem, dobra com `raio` e vira o eixo do tempo em `yDoEixo`, até `xDoFim`.
 * `vaos`: a altura de cada ponto aceso pendurado no trecho que desce; o fio para 18 px antes dele e recomeça 18 px
 * depois, como para antes de qualquer ponto.
 */
export function caminhoDoEixo(ponta: Posicao, yDoEixo: number, xDoFim: number, raio: number, vaos: readonly number[] = []): string {
  const f = (n: number) => String(Math.round(n * 10) / 10)
  // Meio traço acima, como nas outras entradas: o fio de 1,5 px fica inteiro dentro da linha do eixo.
  const y = yDoEixo - 0.25
  let d = `M${f(ponta.x)} ${f(ponta.y)}`
  for (const py of vaos) d += `L${f(ponta.x)} ${f(py - 18)}M${f(ponta.x)} ${f(py + 18)}`
  return `${d}L${f(ponta.x)} ${f(y - raio)}Q${f(ponta.x)} ${f(y)} ${f(ponta.x + raio)} ${f(y)}L${f(xDoFim)} ${f(y)}`
}
