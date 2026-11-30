import { describe, expect, it } from 'vitest'
import {
  alvosDeToque,
  caminho,
  DIA,
  dominioDeTempo,
  dominioDeValor,
  escalaDeTempo,
  escalaDeValor,
  marcasDaRegua,
  trecho,
  viradasDeAno,
} from './escala'

// Datas ao meio-dia local, como o formatar.paraData faz, para o fuso não trocar o dia.
const dia = (ano: number, mes: number, d: number) => new Date(ano, mes - 1, d, 12)

describe('eixo de valor: a regra da maquete', () => {
  it('vai de um quarto abaixo do menor valor a um quarto acima do maior', () => {
    // Hemoglobina glicada: 5,2, 5,0 e 5,4 dão o eixo de 3,75 a 6,75 % (o que a tela diz).
    const [inicio, fim] = dominioDeValor([5.2, 5.0, 5.4])!
    expect(inicio).toBeCloseTo(3.75)
    expect(fim).toBeCloseTo(6.75)
  })

  it('é a mesma regra em todo exame', () => {
    expect(dominioDeValor([151, 160, 146])).toEqual([109.5, 200])
    const [inicio, fim] = dominioDeValor([12.9, 13.0, 13.2])!
    expect(inicio).toBeCloseTo(9.675)
    expect(fim).toBeCloseTo(16.5)
  })

  it('não se estende até a faixa de referência do laudo, e não recebe referência', () => {
    const laudos = [
      { valor: 4.1, referencia: { minimo: 3.5, maximo: 5.5 } },
      { valor: 4.3, referencia: { minimo: 3.5, maximo: 5.5 } },
    ]
    const [inicio, fim] = dominioDeValor(laudos.map((l) => l.valor))!
    expect(inicio).toBeCloseTo(3.075)
    expect(fim).toBeCloseTo(5.375)
    expect(dominioDeValor.length).toBe(1)
    expect(escalaDeValor.length).toBe(2)
  })

  it('não estica o eixo até números redondos', () => {
    const y = escalaDeValor([5.2, 5.0, 5.4], [372, 52])!
    const [inicio, fim] = y.domain()
    expect(inicio).toBeCloseTo(3.75)
    expect(fim).toBeCloseTo(6.75)
  })

  it('valores iguais ficam no meio, com metade do valor de altura', () => {
    const [inicio, fim] = dominioDeValor([8, 8, 8])!
    expect(inicio).toBe(6)
    expect(fim).toBe(10)
    expect(escalaDeValor([8, 8], [100, 0])!(8)).toBeCloseTo(50)
  })

  it('tudo zero não gera eixo de tamanho zero; negativo também tem folga', () => {
    expect(dominioDeValor([0])).toEqual([0, 1])
    expect(dominioDeValor([-4, -2])).toEqual([-5, -1.5])
  })

  it('ignora valor que não é número e devolve null sem dados', () => {
    expect(dominioDeValor([Number.NaN, 3])).toEqual(dominioDeValor([3]))
    expect(dominioDeValor([])).toBeNull()
    expect(dominioDeValor([Number.NaN, Number.POSITIVE_INFINITY])).toBeNull()
    expect(escalaDeValor([], [100, 0])).toBeNull()
  })

  it('põe o maior valor no topo', () => {
    const y = escalaDeValor([10, 20], [100, 0])!
    expect(y(20)).toBeLessThan(y(10))
  })
})

describe('marcas da régua', () => {
  it('são números redondos dentro do eixo, de 2 a 4', () => {
    expect(marcasDaRegua([3.75, 6.75])).toEqual([4, 5, 6])
    expect(marcasDaRegua([109.5, 200])).toEqual([150, 200])
    expect(marcasDaRegua([9.675, 16.5])).toEqual([10, 12, 14, 16])
    expect(marcasDaRegua([242250, 403750])).toEqual([250000, 300000, 350000, 400000])
  })

  it('nunca saem do eixo', () => {
    for (const dominio of [[3.75, 6.75], [0.3, 0.9], [60, 111.25], [3.465, 5.775]] as const) {
      const marcas = marcasDaRegua(dominio)
      expect(marcas.length).toBeGreaterThanOrEqual(2)
      expect(marcas.length).toBeLessThanOrEqual(4)
      for (const m of marcas) {
        expect(m).toBeGreaterThanOrEqual(dominio[0])
        expect(m).toBeLessThanOrEqual(dominio[1])
      }
    }
  })
})

describe('domínio e escala do tempo', () => {
  it('vai do mais antigo ao mais recente, com a folga pedida', () => {
    const [inicio, fim] = dominioDeTempo([dia(2024, 8, 12), dia(2023, 4, 11), dia(2023, 10, 17)], 20)!
    expect(inicio.getTime()).toBe(dia(2023, 3, 22).getTime())
    expect(fim.getTime()).toBe(dia(2024, 9, 1).getTime())
    expect((fim.getTime() - inicio.getTime()) / DIA).toBe(529)
  })

  it('um instante só, sem folga, não gera domínio de tamanho zero', () => {
    const [inicio, fim] = dominioDeTempo([dia(2026, 5, 4)])!
    expect(fim.getTime() - inicio.getTime()).toBe(2 * DIA)
  })

  it('sem instante válido devolve null', () => {
    expect(dominioDeTempo([])).toBeNull()
    expect(dominioDeTempo([new Date(Number.NaN)])).toBeNull()
  })

  it('leva as pontas do domínio às pontas da faixa', () => {
    const dominio: [Date, Date] = [dia(2025, 1, 1), dia(2026, 1, 1)]
    const x = escalaDeTempo(dominio, [60, 1000])
    expect(x(dominio[0])).toBe(60)
    expect(x(dominio[1])).toBe(1000)
  })

  it('marca cada virada de ano dentro do domínio, ao meio-dia', () => {
    expect(viradasDeAno([dia(2024, 6, 1), dia(2026, 3, 1)])).toEqual([new Date(2025, 0, 1, 12), new Date(2026, 0, 1, 12)])
    expect(viradasDeAno([dia(2026, 1, 5), dia(2026, 11, 20)])).toEqual([])
  })
})

describe('a linha do gráfico', () => {
  it('um ponto só não gera linha', () => {
    expect(caminho([])).toBeNull()
    expect(caminho([{ x: 10, y: 20 }])).toBeNull()
  })

  it('liga os pontos com trechos retos, sem suavização', () => {
    expect(
      caminho([
        { x: 0, y: 10 },
        { x: 50, y: 20 },
      ]),
    ).toBe('M0,10L50,20')
    expect(
      caminho([
        { x: 0, y: 10 },
        { x: 50, y: 40 },
        { x: 80, y: 5 },
      ]),
    ).not.toMatch(/[CQSTAZ]/i)
  })

  it('posição que não é número não vira NaN', () => {
    expect(
      caminho([
        { x: 0, y: 10 },
        { x: Number.NaN, y: 20 },
      ]),
    ).toBeNull()
  })

  it('para antes de tocar em cada ponto, como o fio', () => {
    // Trecho horizontal de 100 px: começa 12 px depois do primeiro ponto e acaba 18 px antes do segundo.
    expect(trecho({ x: 0, y: 50 }, { x: 100, y: 50 }, 12, 18)).toBe('M12,50L82,50')
    // Na diagonal 3-4-5, a folga é medida ao longo da linha.
    expect(trecho({ x: 0, y: 0 }, { x: 30, y: 40 }, 10, 10)).toBe('M6,8L24,32')
  })

  it('pontos perto demais não deixam trecho', () => {
    expect(trecho({ x: 0, y: 0 }, { x: 20, y: 0 }, 10, 10)).toBeNull()
  })
})

describe('alvo de toque', () => {
  it('ponto isolado tem 44 px', () => {
    expect(alvosDeToque([{ x: 100, y: 50 }])[0]).toEqual({ x: 100, y: 50, raio: 22, esquerda: 78, direita: 122 })
  })

  it('pontos próximos dividem o espaço no meio, sem um cobrir o outro', () => {
    const [a, b] = alvosDeToque([
      { x: 100, y: 50 },
      { x: 110, y: 60 },
    ])
    expect(a).toMatchObject({ esquerda: 78, direita: 105 })
    expect(b).toMatchObject({ esquerda: 105, direita: 132 })
  })

  it('mantém a ordem recebida e divide o mesmo x', () => {
    const [a, b] = alvosDeToque([
      { x: 100, y: 10 },
      { x: 100, y: 90 },
    ])
    expect(a).toMatchObject({ esquerda: 78, direita: 100 })
    expect(b).toMatchObject({ esquerda: 100, direita: 122 })
  })
})
