import { describe, expect, it } from 'vitest'
import { andar, larguraDaPaginaInteira, limitar, limitesDaLargura, mudarTamanho, naLarguraDaJanela, vistaInicial } from './conta.ts'

const janela = { largura: 660, altura: 752 }
const a4 = 297 / 210

describe('visor', () => {
  it('no computador abre com a página inteira na largura da janela, do alto', () => {
    const inicio = vistaInicial(janela, a4, 992)
    expect(inicio).toEqual({ largura: 660, x: 0, y: 0 })
    expect(naLarguraDaJanela(inicio, janela)).toBe(true)
  })

  it('no telefone abre em tamanho de leitura, no alto à esquerda', () => {
    expect(vistaInicial({ largura: 390, altura: 206 }, a4, 694, 'telefone')).toEqual({ largura: 694, x: 0, y: 0 })
  })

  it('antes de medir a janela, abre em tamanho de leitura', () => {
    expect(vistaInicial({ largura: 0, altura: 0 }, a4, 992).largura).toBe(992)
  })

  it('o papel não sai da janela quando a pessoa arrasta', () => {
    const inicio = limitar({ largura: 992, x: 0, y: 0 }, janela, a4)
    expect(andar(inicio, 100, 100, janela, a4)).toEqual(inicio)
    const fundo = andar(inicio, -5000, -5000, janela, a4)
    expect(fundo.x).toBe(660 - 992)
    expect(fundo.y).toBeCloseTo(752 - 992 * a4, 6)
  })

  it('na largura da janela, o papel só anda para baixo', () => {
    const inicio = vistaInicial(janela, a4, 992)
    const descido = andar(inicio, -100, -100, janela, a4)
    expect(descido.x).toBe(0)
    expect(descido.y).toBe(-100)
    expect(naLarguraDaJanela(descido, janela)).toBe(true)
  })

  it('página inteira cabe na janela', () => {
    const largura = larguraDaPaginaInteira(janela, a4)
    expect(largura * a4).toBeLessThanOrEqual(752 + 1e-9)
    expect(largura).toBeLessThanOrEqual(660)
  })

  it('papel menor que a janela fica no alto, no meio da largura', () => {
    const v = limitar({ largura: 400, x: -50, y: 30 }, janela, a4)
    expect(v).toEqual({ largura: 400, x: 130, y: 0 })
  })

  it('mais perto mantém parado o ponto do meio, dentro dos limites', () => {
    const limites = limitesDaLargura(janela, a4, 992)
    const inicio = { largura: 992, x: -100, y: -200 }
    const centro = { x: 330, y: 376 }
    const perto = mudarTamanho(inicio, 992 * 1.25, centro, janela, a4, limites)
    // o ponto do papel que estava no meio da janela continua no meio
    const antes = (centro.x - inicio.x) / inicio.largura
    const depois = (centro.x - perto.x) / perto.largura
    expect(depois).toBeCloseTo(antes, 6)
    expect(mudarTamanho(inicio, 99999, centro, janela, a4, limites).largura).toBe(limites.max)
    expect(mudarTamanho(inicio, 1, centro, janela, a4, limites).largura).toBe(limites.min)
  })

  it('mais perto a partir da largura da janela deixa de estar nela', () => {
    const limites = limitesDaLargura(janela, a4, 992)
    const inicio = vistaInicial(janela, a4, 992)
    const perto = mudarTamanho(inicio, inicio.largura * 1.25, { x: 330, y: 376 }, janela, a4, limites)
    expect(perto.largura).toBeCloseTo(825, 6)
    expect(naLarguraDaJanela(perto, janela)).toBe(false)
  })
})
