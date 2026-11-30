import { describe, expect, it } from 'vitest'
import { caminhoDaEntrada, desenhadoAte, fracaoNoInstante, instanteDaFracao, planejarDesenho } from './desenho.ts'

describe('fracaoNoInstante e instanteDaFracao', () => {
  it('são inversas uma da outra', () => {
    for (const f of [0, 0.1, 0.5, 0.9, 1]) expect(fracaoNoInstante(instanteDaFracao(f, 1.8), 1.8)).toBeCloseTo(f, 6)
  })
  it('a ponta anda mais no começo do que no fim (desacelera)', () => {
    expect(fracaoNoInstante(0.9, 1.8)).toBeGreaterThan(0.5)
  })
})

describe('planejarDesenho', () => {
  it('desce de uma vez: cada trecho começa onde o anterior termina, depois do atraso', () => {
    const plano = planejarDesenho([100, 50, 50], 1.8, 0.3)
    const [a, b, c] = plano.trechos
    expect(a?.inicio).toBeCloseTo(0.3, 6)
    expect((a?.inicio ?? 0) + (a?.duracao ?? 0)).toBeCloseTo(b?.inicio ?? -1, 6)
    expect((b?.inicio ?? 0) + (b?.duracao ?? 0)).toBeCloseTo(c?.inicio ?? -1, 6)
    expect((c?.inicio ?? 0) + (c?.duracao ?? 0)).toBeCloseTo(2.1, 6)
    expect(plano.fim).toBeCloseTo(2.1, 6)
    expect(plano.total).toBe(200)
  })

  it('o trecho de mesmo tamanho leva mais tempo no fim do que no começo', () => {
    const plano = planejarDesenho([100, 100], 1.8, 0)
    expect(plano.trechos[1]?.duracao).toBeGreaterThan(plano.trechos[0]?.duracao ?? Infinity)
  })

  it('trecho vazio (o fio passa reto ou acaba no ponto) não toma tempo', () => {
    const plano = planejarDesenho([100, 0, 100], 1.8, 0)
    expect(plano.trechos[1]?.duracao).toBe(0)
  })

  it('quando a lista cresce depois, o que já estava desenhado fica inteiro e a ponta continua dali', () => {
    const plano = planejarDesenho([100, 40, 60, 200], 1.8, 0.3, 140)
    expect(plano.trechos[0]).toEqual({ inicio: 0, duracao: 0, chega: 0 })
    expect(plano.trechos[1]).toEqual({ inicio: 0, duracao: 0, chega: 0 })
    expect(plano.trechos[2]?.inicio).toBe(0)
    expect(plano.fim).toBeGreaterThan(0)
    expect(plano.fim).toBeLessThanOrEqual(1.8)
  })

  it('sem nada novo, não anima', () => {
    const plano = planejarDesenho([100, 50], 1.8, 0.3, 150)
    expect(plano.fim).toBe(0)
    expect(plano.trechos.every((t) => t.duracao === 0)).toBe(true)
  })
})

describe('desenhadoAte', () => {
  it('mede quanto do fio já estava na tela num instante', () => {
    const comprimentos = [100, 100]
    const plano = planejarDesenho(comprimentos, 1.8, 0)
    expect(desenhadoAte(plano, comprimentos, 0)).toBe(0)
    expect(desenhadoAte(plano, comprimentos, 10)).toBe(200)
    const meio = desenhadoAte(plano, comprimentos, 0.5)
    expect(meio).toBeGreaterThan(0)
    expect(meio).toBeLessThan(200)
  })
})

describe('caminhoDaEntrada', () => {
  it('reto quando a pipa está na vertical do fio (topo curto)', () => {
    expect(caminhoDaEntrada({ x: 736, y: 82 }, { x: 736, y: 208 })).toBe('M736 82 L736 208')
  })
  it('sai igual à curva da maquete no topo grande do computador', () => {
    expect(caminhoDaEntrada({ x: 86.3, y: 144 }, { x: 168, y: 246 })).toBe('M86.3 144 C86.3 182 168 172 168 216 L168 246')
  })
  it('no telefone, a curva curta desce 64 px e segue reta até a lista', () => {
    const d = caminhoDaEntrada({ x: 38.3, y: 112 }, { x: 28, y: 192 })
    expect(d.startsWith('M38.3 112 C38.3 ')).toBe(true)
    expect(d.endsWith(' 28 176 L28 192')).toBe(true)
  })
  it('a curva não passa do alto da lista', () => {
    expect(caminhoDaEntrada({ x: 157.9, y: 312 }, { x: 232, y: 370 }).endsWith(' 232 370')).toBe(true)
  })
  it('nada a desenhar se a lista está acima da pipa', () => {
    expect(caminhoDaEntrada({ x: 10, y: 200 }, { x: 10, y: 100 })).toBe('')
  })
})
