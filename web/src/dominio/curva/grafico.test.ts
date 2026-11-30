// As posições conferidas com as contas da maquete (python -I web/maquetes/geradores/gerar-40-exames.py <saída>).
import { describe, expect, it } from 'vitest'
import { numero } from '../formatar'
import {
  caminhoDoEixo,
  desenharGrande,
  quemEscreveOValor,
  desenharPequeno,
  faixaDoTempo,
  lugarDoBalao,
  lugarDoResumo,
  marcasDeAno,
  rotuloEmCima,
  tempoDosExames,
  type ValorDoGrafico,
} from './grafico'

const HBA1C: ValorDoGrafico[] = [
  { dataColeta: '2023-04-11', valor: 5.2, laboratorio: 'Laboratório Quelvara' },
  { dataColeta: '2023-10-17', valor: 5.0, laboratorio: 'Laboratório Quelvara' },
  { dataColeta: '2024-08-12', valor: 5.4, laboratorio: 'Lumeral' },
]
const CENA: ValorDoGrafico = { dataColeta: '2024-03-19', valor: 5.1, laboratorio: 'Laboratório Quelvara' }
const DATAS = HBA1C.map((v) => v.dataColeta)
const umaCasa = (v: number) => numero(v, 1)

const computador = tempoDosExames(DATAS, 1440, 'computador')!
const telefone = tempoDosExames(DATAS, 390, 'telefone')!

function grande(valores: readonly ValorDoGrafico[], escolhido: number | null = null, largura = 1440, arranjo: 'computador' | 'telefone' = 'computador') {
  return desenharGrande({
    valores,
    tempo: arranjo === 'computador' ? tempoDosExames(DATAS, largura, arranjo)! : telefone,
    largura,
    arranjo,
    escolhido,
    formatar: umaCasa,
    formatarMarca: umaCasa,
    unidade: '%',
  })!
}

describe('o tempo comum da lista e do gráfico aberto', () => {
  it('ocupa de 184 a 224 da direita no computador e de 56 a 72 da direita no telefone', () => {
    expect(faixaDoTempo(1440, 'computador')).toEqual([184, 1216])
    expect(faixaDoTempo(390, 'telefone')).toEqual([56, 318])
    expect(faixaDoTempo(1024, 'computador')).toEqual([184, 800])
  })

  it('põe cada coleta no x da maquete, com 20 dias de folga de cada lado', () => {
    expect(computador.x('2023-04-11')).toBeCloseTo(223.02, 1)
    expect(computador.x('2023-10-17')).toBeCloseTo(591.73, 1)
    expect(computador.x('2024-08-12')).toBeCloseTo(1176.98, 1)
    expect(computador.x('2024-03-19')).toBeCloseTo(892.2, 1)
    expect(telefone.x('2023-04-11')).toBeCloseTo(65.9, 1)
    expect(telefone.x('2023-10-17')).toBeCloseTo(159.5, 1)
    expect(telefone.x('2024-08-12')).toBeCloseTo(308.1, 1)
  })

  it('sem nenhuma data, não há tempo', () => {
    expect(tempoDosExames([], 1440, 'computador')).toBeNull()
  })
})

describe('marcas de ano no eixo da lista', () => {
  it('escreve 2023 no começo do tempo e marca a virada para 2024 em x 740', () => {
    const [inicio, virada] = marcasDeAno(computador, 'computador', 30)
    expect(inicio).toMatchObject({ ano: 2023, x: 184, virada: false, rotulo: { x: 184, y: 30, texto: '2023' } })
    expect(virada!.ano).toBe(2024)
    expect(virada!.virada).toBe(true)
    expect(virada!.x).toBeCloseTo(740, 0)
    expect(virada!.rotulo!.x).toBeCloseTo(748, 0)
  })

  it('no telefone, a virada fica em x 197 e o ano 6 px depois', () => {
    const [, virada] = marcasDeAno(telefone, 'telefone', 25)
    expect(virada!.x).toBeCloseTo(197.2, 0)
    expect(virada!.rotulo!.x).toBeCloseTo(203.2, 0)
  })

  it('quando dois anos não cabem lado a lado, fica o mais recente', () => {
    const tempo = tempoDosExames(['2023-12-25', '2024-06-01'], 390, 'telefone')!
    const marcas = marcasDeAno(tempo, 'telefone', 25)
    expect(marcas.map((m) => m.ano)).toEqual([2023, 2024])
    expect(marcas[0]!.rotulo).toBeNull()
    expect(marcas[1]!.rotulo?.texto).toBe('2024')
  })
})

describe('rótulo em cima ou embaixo', () => {
  it('fica do lado em que não cai na linha', () => {
    expect([0, 1, 2].map((i) => rotuloEmCima([5.2, 5.0, 5.4], i))).toEqual([true, false, true])
    expect([0, 1, 2].map((i) => rotuloEmCima([151, 160, 146], i))).toEqual([false, true, false])
    expect(rotuloEmCima([7], 0)).toBe(true)
  })
})

describe('o gráfico pequeno da lista', () => {
  it('põe os pontos da hemoglobina glicada onde a maquete põe, no y da linha', () => {
    const d = desenharPequeno(HBA1C, computador, 'computador', umaCasa)!
    expect(d.pontos.map((p) => [Number(p.x.toFixed(1)), Number(p.y.toFixed(1))])).toEqual([
      [223, 66.6],
      [591.7, 69],
      [1177, 64.2],
    ])
  })

  it('escreve o primeiro valor à esquerda do ponto, os do meio em cima ou embaixo, e não o último', () => {
    const d = desenharPequeno(HBA1C, computador, 'computador', umaCasa)!
    expect(d.rotulos.map((r) => [r.texto, Number(r.x.toFixed(1)), Number(r.y.toFixed(1)), r.ancora])).toEqual([
      ['5,2', 211, 71.6, 'end'],
      ['5,0', 591.7, 90, 'middle'],
    ])
  })

  it('a linha para 10 px antes de cada ponto', () => {
    const d = desenharPequeno(HBA1C, computador, 'computador', umaCasa)!
    expect(d.trechos).toHaveLength(2)
    const [, x0] = /^M([\d.]+),/.exec(d.trechos[0]!)!
    expect(Number(x0)).toBeCloseTo(223.02 + 10, 0)
  })

  it('no telefone, segue as medidas da maquete', () => {
    const d = desenharPequeno(HBA1C, telefone, 'telefone', umaCasa)!
    expect(d.pontos.map((p) => Number(p.y.toFixed(1)))).toEqual([66.5, 68.7, 64.4])
    expect(d.rotulos.map((r) => [r.texto, Number(r.x.toFixed(1))])).toEqual([
      ['5,2', 56.9],
      ['5,0', 159.5],
    ])
  })

  it('um valor só: um ponto, sem linha', () => {
    const d = desenharPequeno([{ dataColeta: '2024-08-12', valor: 55 }], computador, 'computador', String)!
    expect(d.pontos).toHaveLength(1)
    expect(d.trechos).toEqual([])
  })
})

describe('o gráfico aberto', () => {
  it('põe os três pontos da hemoglobina glicada onde a maquete põe (320 px de valor, de y 52 a 372)', () => {
    const d = grande(HBA1C)
    expect(d.dominio[0]).toBeCloseTo(3.75)
    expect(d.dominio[1]).toBeCloseTo(6.75)
    // Na tela o svg começa em y 228: 5,2 em 445,3, 5,0 em 466,7 e 5,4 em 424.
    expect(d.pontos.map((p) => [Number(p.x.toFixed(1)), Number((p.y + 228).toFixed(1))])).toEqual([
      [223, 445.3],
      [591.7, 466.7],
      [1177, 424],
    ])
  })

  it('escreve o valor em cada ponto, do lado em que não cai na linha', () => {
    const d = grande(HBA1C)
    expect(d.pontos.map((p) => [p.rotulo!.texto, Number((p.rotulo!.y - p.y).toFixed(0))])).toEqual([
      ['5,2', -16],
      ['5,0', 36],
      ['5,4', -16],
    ])
  })

  it('o ponto escolhido leva o valor embaixo, e a linha para 18 px antes dele', () => {
    const d = grande(HBA1C, 2)
    expect(d.pontos[2]!.escolhido).toBe(true)
    expect(d.pontos[2]!.rotulo!.y - d.pontos[2]!.y).toBe(43)
    const fim = /L([\d.]+),([\d.]+)$/.exec(d.trechos[1]!)!
    const distancia = Math.hypot(Number(fim[1]) - d.pontos[2]!.x, Number(fim[2]) - d.pontos[2]!.y)
    expect(distancia).toBeCloseTo(18)
    const inicio = /^M([\d.]+),([\d.]+)/.exec(d.trechos[0]!)!
    expect(Math.hypot(Number(inicio[1]) - d.pontos[0]!.x, Number(inicio[2]) - d.pontos[0]!.y)).toBeCloseTo(12)
  })

  it('o 5,1 de 19/03/2024 entra entre 17/10/2023 e 12/08/2024, e a escala não muda', () => {
    const d = grande([HBA1C[0]!, HBA1C[1]!, CENA, HBA1C[2]!])
    expect(d.dominio).toEqual(grande(HBA1C).dominio)
    expect(Number(d.pontos[2]!.x.toFixed(1))).toBe(892.2)
    expect(Number((d.pontos[2]!.y + 228).toFixed(0))).toBe(456)
    expect(d.pontos[2]!.rotulo!.y).toBeGreaterThan(d.pontos[2]!.y)
    expect(d.trechos).toHaveLength(3)
  })

  it('pendura as datas e os laboratórios no eixo do tempo, em y 402', () => {
    const d = grande(HBA1C)
    expect(d.datas.map((x) => x.data?.texto)).toEqual(['11/04/2023', '17/10/2023', '12/08/2024'])
    expect(d.datas.map((x) => x.laboratorio?.texto)).toEqual(['Laboratório Quelvara', 'Laboratório Quelvara', 'Lumeral'])
    expect(d.datas[0]!.data!.y).toBe(430)
    expect(d.datas[0]!.laboratorio!.y).toBe(449)
  })

  it('no telefone, a data que cairia em cima da vizinha some (a tabela tem todas), e o tique fica', () => {
    const d = grande([HBA1C[0]!, HBA1C[1]!, CENA, HBA1C[2]!], null, 390, 'telefone')
    expect(d.datas.map((x) => x.data?.texto ?? null)).toEqual(['11/04/2023', '17/10/2023', null, '12/08/2024'])
    expect(d.datas.every((x) => x.tique.startsWith('M'))).toBe(true)
    expect(d.datas.every((x) => x.laboratorio === null)).toBe(true)
  })

  it('a régua tem marcas redondas dentro do eixo, sem linha de grade, e diz a unidade', () => {
    const d = grande(HBA1C)
    expect(d.regua.map((m) => [m.rotulo.texto, Number((m.y + 228).toFixed(0)), m.rotulo.x])).toEqual([
      ['4,0', 573, 1248],
      ['5,0', 467, 1248],
      ['6,0', 360, 1248],
    ])
    expect(d.unidade).toMatchObject({ texto: 'em %', x: 1248 })
  })

  it('no telefone estreito, número grande da régua encosta na margem direita de 16 px', () => {
    const tempo = tempoDosExames(['2024-08-12'], 390, 'telefone')!
    const d = desenharGrande({
      valores: [{ dataColeta: '2024-08-12', valor: 323000, laboratorio: null }],
      tempo,
      largura: 390,
      arranjo: 'telefone',
      escolhido: null,
      formatar: (v) => numero(v, 0),
      formatarMarca: (v) => numero(v, 0),
      unidade: '/mm³',
    })!
    expect(d.regua.every((m) => m.rotulo.ancora === 'end' && m.rotulo.x === 374)).toBe(true)
    expect(d.pontos[0]!.rotulo!.texto).toBe('323.000')
  })

  it('cada ponto tem alvo de toque de 44 px', () => {
    const d = grande(HBA1C)
    for (const p of d.pontos) expect(p.alvo.direita - p.alvo.esquerda).toBe(44)
  })
})

describe('dois valores iguais no mesmo dia (o mesmo laudo enviado duas vezes)', () => {
  const REPETIDO: ValorDoGrafico[] = [
    { dataColeta: '2024-03-19', valor: 4.9, laboratorio: 'Laboratório Quelvara' },
    { dataColeta: '2024-03-19', valor: 4.9, laboratorio: 'Laboratório Quelvara' },
    { dataColeta: '2024-08-12', valor: 5.5, laboratorio: 'Lumeral' },
  ]

  it('no gráfico aberto, o valor é escrito uma vez só em volta do ponto; os três pontos continuam lá', () => {
    const d = grande(REPETIDO)
    expect(d.pontos).toHaveLength(3)
    expect(d.pontos.map((p) => p.rotulo?.texto ?? null)).toEqual(['4,9', null, '5,5'])
  })

  it('com um dos dois escolhido, quem escreve é o escolhido', () => {
    expect(grande(REPETIDO, 1).pontos.map((p) => p.rotulo?.texto ?? null)).toEqual([null, '4,9', '5,5'])
  })

  it('no gráfico pequeno, também uma vez só', () => {
    const d = desenharPequeno(REPETIDO, computador, 'computador', umaCasa)!
    expect(d.rotulos.map((r) => r.texto)).toEqual(['4,9'])
  })

  it('mesmo dia com valores diferentes: cada um escreve o seu', () => {
    expect(quemEscreveOValor([{ x: 10, texto: '4,9' }, { x: 10, texto: '5,2' }, { x: 40, texto: '4,9' }])).toEqual([true, true, true])
  })
})

describe('o balão do valor escolhido', () => {
  const linha = grande(HBA1C).pontos.map((p) => ({ x: p.x, y: p.y }))

  it('no último ponto, abre para a esquerda, 28 px acima do ponto (ponto-c)', () => {
    const lugar = lugarDoBalao({ ponto: linha[2]!, linha, larguraDoBalao: 480, alturaDoBalao: 220, minimo: 104, maximo: 1400, topoMinimo: -112 })
    expect(Math.round(lugar.esquerda)).toBe(725)
    expect(lugar.lado).toBe('acima')
    expect(Math.round(lugar.y + 228)).toBe(396)
    expect(lugar.ligacao.map((y) => Math.round(y + 228))).toEqual([396, 409])
  })

  it('no ponto do meio, abre para a direita e fica acima da linha que passa embaixo (ponto-familia-c)', () => {
    const lugar = lugarDoBalao({ ponto: linha[1]!, linha, larguraDoBalao: 520, alturaDoBalao: 220, minimo: 104, maximo: 1400, topoMinimo: -112 })
    expect(Math.round(lugar.esquerda)).toBe(568)
    // A maquete põe o pé em 422,7; a conta da linha embaixo do balão dá 420,5.
    expect(lugar.y + 228).toBeGreaterThan(418)
    expect(lugar.y + 228).toBeLessThan(424)
  })

  it('quando o valor de outro ponto entraria no balão, encosta o balão na borda em vez de cobrir o valor', () => {
    // Colesterol total: o 160 de 17/10/2023 fica alto, e o balão do download (600 px) do 146 cobriria o valor dele.
    const colesterol = [
      { x: 223, y: 217.3 },
      { x: 591.7, y: 193.4 },
      { x: 1177, y: 242.9 },
    ]
    const lugar = lugarDoBalao({ ponto: colesterol[2]!, linha: colesterol, larguraDoBalao: 600, alturaDoBalao: 270, minimo: 104, maximo: 1400, topoMinimo: -112 })
    expect(lugar).toMatchObject({ esquerda: 800, lado: 'acima' })
    // O pé fica 10 px acima da linha que sobe para o 160, na borda esquerda do balão.
    expect(lugar.y).toBeCloseTo(201, 0)
  })

  it('quando em cima não cabe, desce para baixo do ponto', () => {
    const lugar = lugarDoBalao({ ponto: { x: 900, y: 120 }, linha: [], larguraDoBalao: 600, alturaDoBalao: 300, minimo: 104, maximo: 1400, topoMinimo: -112 })
    expect(lugar).toMatchObject({ lado: 'abaixo', y: 148, ligacao: [135, 148] })
  })

  it('com o balão embaixo, o valor do ponto escolhido vai para cima', () => {
    const d = desenharGrande({
      valores: HBA1C,
      tempo: computador,
      largura: 1440,
      arranjo: 'computador',
      escolhido: 2,
      formatar: umaCasa,
      formatarMarca: umaCasa,
      unidade: '%',
      rotuloDoEscolhido: 'cima',
    })!
    expect(d.pontos[2]!.rotulo!.y).toBeLessThan(d.pontos[2]!.y)
  })
})

describe('o resumo ao passar o mouse', () => {
  const sobrepoe = (a: { esquerda: number; topo: number }, w: number, h: number, b: { x: number; y: number }, raio: number) =>
    b.x + raio > a.esquerda && b.x - raio < a.esquerda + w && b.y + raio > a.topo && b.y - raio < a.topo + h

  it('fica ao lado do ponto, sem cobrir outro ponto nem o valor escrito de outro ponto', () => {
    const desenho = grande(HBA1C)
    for (const ponto of desenho.pontos) {
      const lugar = lugarDoResumo({
        ponto,
        pontos: desenho.pontos,
        larguraDoResumo: 180,
        alturaDoResumo: 104,
        minimo: 104,
        maximo: 1432,
        topoMinimo: 0,
        base: 396,
        letraDoValor: 26,
      })
      expect(lugar.esquerda).toBeGreaterThanOrEqual(104)
      expect(lugar.esquerda + 180).toBeLessThanOrEqual(1432)
      expect(lugar.topo).toBeGreaterThanOrEqual(0)
      expect(lugar.topo + 104).toBeLessThanOrEqual(396)
      for (const outro of desenho.pontos) {
        // Nenhum ponto embaixo do resumo, nem o dele.
        expect(sobrepoe(lugar, 180, 104, outro, 6)).toBe(false)
        if (outro === ponto || !outro.rotulo) continue
        // O valor escrito de outro ponto fica à vista (a caixa do texto, com a letra de 26 px).
        const largura = outro.rotulo.texto.length * 0.6 * 26
        const caixa = { esquerda: outro.rotulo.x - largura / 2, direita: outro.rotulo.x + largura / 2, topo: outro.rotulo.y - 20, base: outro.rotulo.y + 6 }
        const cruza = caixa.esquerda < lugar.esquerda + 180 && lugar.esquerda < caixa.direita && caixa.topo < lugar.topo + 104 && lugar.topo < caixa.base
        expect(cruza).toBe(false)
      }
    }
  })

  it('perto da borda direita, abre para a esquerda', () => {
    const desenho = grande(HBA1C)
    const ultimo = desenho.pontos[2]!
    const lugar = lugarDoResumo({
      ponto: ultimo,
      pontos: desenho.pontos,
      larguraDoResumo: 180,
      alturaDoResumo: 104,
      minimo: 104,
      maximo: ultimo.x + 60,
      topoMinimo: 0,
      base: 396,
      letraDoValor: 26,
    })
    expect(lugar.esquerda + 180).toBeLessThanOrEqual(ultimo.x + 60)
  })
})

describe('o fio que vira o eixo do tempo', () => {
  it('desce da pipa, dobra com raio 24 e corre em y 204 até x 1216 (lista-c)', () => {
    expect(caminhoDoEixo({ x: 72, y: 82 }, 204, 1216, 24)).toBe('M72 82L72 179.8Q72 203.8 96 203.8L1216 203.8')
  })

  it('para antes do ponto aceso do aviso e recomeça depois (aguardando-c)', () => {
    expect(caminhoDoEixo({ x: 72, y: 82 }, 292, 1216, 24, [162])).toBe(
      'M72 82L72 144M72 180L72 267.8Q72 291.8 96 291.8L1216 291.8',
    )
  })

  it('no telefone, dobra com raio 16 (lista-t)', () => {
    expect(caminhoDoEixo({ x: 28, y: 66 }, 184, 318, 16)).toBe('M28 66L28 167.8Q28 183.8 44 183.8L318 183.8')
  })
})
