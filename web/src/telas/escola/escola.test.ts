// As regras da tela da escola: o cartão (crise primeiro), a ordem dos avisos, a conta da observação como o back
// faz, as datas e a observação que pode ter sido guardada numa tentativa sem resposta. O relógio de falta de uso,
// que vale em toda tela da escola, é testado na moldura (moldura/relogio.test.ts). Só dado fictício.
import { describe, expect, it } from 'vitest'
import { separarLinhas } from '../../api/adaptadores/escola.ts'
import type { Aviso } from '../../api/modelos.ts'
import { horaDoCiente, separarAvisos, temCiente } from './avisos.ts'
import { trechosDoSobre } from '../../ui/LinhasDoSobre.tsx'
import { arrumarCartao } from './cartao.ts'
import { lerGuardada } from './comum.ts'
import { dataNoFio, diaDaObservacao, hora, quandoChegou, quandoMarcou } from './quando.ts'
import {
  acharGuardada,
  conferirObservacao,
  FOLGA_DO_RELOGIO_MS,
  LIMITE_DO_TEMA,
  LIMITE_DO_TEXTO,
  oQueCortar,
  temTextoNaoGuardado,
} from './regras.ts'

const CARTAO = [
  'Comunicação: frases curtas, com apoio visual.',
  'O que acalma: fone abafador e um canto calmo.',
  'Numa crise: levar para um lugar calmo e falar baixo. Não segurar pelo braço.',
  'Gosta muito de dinossauros.',
  'Restrição alimentar: nenhuma informada.',
].join('\n')

describe('o cartão "Sobre a criança"', () => {
  it('põe a linha da crise primeiro e deixa o resto na ordem em que a família escreveu', () => {
    const { crise, resto } = arrumarCartao(separarLinhas(CARTAO))
    expect(crise).toEqual([
      { titulo: 'Numa crise', texto: 'levar para um lugar calmo e falar baixo. Não segurar pelo braço.', ehCrise: true },
    ])
    expect(resto.map((l) => l.titulo ?? l.texto)).toEqual([
      'Comunicação',
      'O que acalma',
      'Gosta muito de dinossauros.',
      'Restrição alimentar',
    ])
  })

  it('acha a crise escrita de outro jeito ("Em caso de crise", sem acento, em maiúscula)', () => {
    for (const linha of ['Em caso de crise: chamar a mãe.', 'CRISE: canto calmo.', 'Se tiver uma crise: falar baixo.']) {
      expect(arrumarCartao(separarLinhas(linha)).crise).toHaveLength(1)
    }
  })

  it('sem títulos, mostra o texto como veio: nada vira crise, nada muda de ordem', () => {
    const livre = 'Ele gosta de música.\nNuma crise, levar para o canto calmo.\nFala pouco de manhã.'
    const { crise, resto } = arrumarCartao(separarLinhas(livre))
    expect(crise).toEqual([])
    expect(resto.map((l) => l.texto)).toEqual(livre.split('\n'))
    expect(trechosDoSobre(resto).every((t) => t.tipo === 'texto')).toBe(true)
  })

  it('junta as linhas com título seguidas numa lista e deixa cada linha sem título como parágrafo', () => {
    const { resto } = arrumarCartao(separarLinhas(CARTAO))
    expect(trechosDoSobre(resto).map((t) => (t.tipo === 'lista' ? t.linhas.length : 'texto'))).toEqual([2, 'texto', 1])
  })
})

function aviso(parcial: Partial<Aviso> & { id: string; criadoEm: string }): Aviso {
  return {
    texto: 'Aviso fictício.',
    origem: 'familia',
    autor: null,
    encerradoEm: null,
    lido: false,
    cienteEm: null,
    podeMarcarCiente: true,
    ...parcial,
  }
}

describe('a ordem dos avisos', () => {
  const novo = aviso({ id: 'novo', criadoEm: '2026-11-27T10:30:00.000Z' })
  const maisNovo = aviso({ id: 'mais-novo', criadoEm: '2026-11-28T10:40:00.000Z', origem: 'profissional' })
  const visto = aviso({
    id: 'visto',
    criadoEm: '2026-11-18T14:30:00.000Z',
    lido: true,
    podeMarcarCiente: false,
    cienteEm: '2026-11-19T11:20:00.000Z',
  })

  it('sem ciente no alto (o mais novo é o da vez), com ciente depois do cartão', () => {
    const tela = separarAvisos([visto, novo, maisNovo], new Map())
    expect(tela.noAlto.map((a) => a.id)).toEqual(['mais-novo', 'novo'])
    expect(tela.vistos.map((a) => a.id)).toEqual(['visto'])
    expect(tela.daVez).toBe('mais-novo')
  })

  it('o aviso marcado agora não pula de lugar, nem enquanto o pedido anda, nem depois que o back o manda como lido', () => {
    const andando = separarAvisos([novo, visto], new Map([['novo', null]]))
    expect(andando.noAlto.map((a) => a.id)).toEqual(['novo'])
    expect(andando.daVez).toBe('novo')

    const lidoNoBack = { ...novo, lido: true, podeMarcarCiente: false, cienteEm: '2026-11-28T11:12:00.000Z' }
    const depois = separarAvisos([visto, lidoNoBack], new Map([['novo', '2026-11-28T11:12:05.000Z']]))
    expect(depois.noAlto.map((a) => a.id)).toEqual(['novo'])
    expect(depois.vistos.map((a) => a.id)).toEqual(['visto'])
    expect(depois.daVez).toBeNull()
    expect(horaDoCiente(lidoNoBack, new Map())).toBe('2026-11-28T11:12:00.000Z')
  })

  it('sem a hora do back (back de hoje), vale a hora do clique; aviso que a escola escreveu não diz que ela marcou', () => {
    const semHora = { ...novo, lido: true, podeMarcarCiente: false }
    expect(horaDoCiente(semHora, new Map([['novo', '2026-11-28T11:12:05.000Z']]))).toBe('2026-11-28T11:12:05.000Z')
    expect(temCiente(semHora, new Map())).toBe(true)
    expect(temCiente({ ...semHora, origem: 'escola' }, new Map())).toBe(false)
    expect(temCiente(novo, new Map())).toBe(false)
  })
})

describe('a observação, contada como o back conta', () => {
  it('conta sem os espaços das pontas', () => {
    expect(conferirObservacao('  Rotina  ', `  ${'a'.repeat(LIMITE_DO_TEXTO)}\n\n `)).toEqual({
      temaVazio: false,
      textoVazio: false,
      temaPassou: 0,
      textoPassou: 0,
    })
    expect(conferirObservacao('   ', ' \n ')).toMatchObject({ temaVazio: true, textoVazio: true })
  })

  it('diz quanto passou do limite, sem cortar nada', () => {
    const c = conferirObservacao('t'.repeat(LIMITE_DO_TEMA + 5), 'x'.repeat(LIMITE_DO_TEXTO + 36))
    expect(c).toMatchObject({ temaPassou: 5, textoPassou: 36 })
    expect(oQueCortar(c)).toBe('Corte 36 caracteres do texto e 5 caracteres do tema para guardar.')
    expect(oQueCortar({ ...c, temaPassou: 0 })).toBe('Corte 36 caracteres para guardar.')
    expect(oQueCortar({ ...c, temaPassou: 0 }, true)).toBe('Corte 36 caracteres')
    expect(oQueCortar({ ...c, textoPassou: 0, temaPassou: 1 })).toBe('Corte 1 caractere do tema para guardar.')
    expect(oQueCortar({ ...c, textoPassou: 1200, temaPassou: 0 })).toBe('Corte 1.200 caracteres para guardar.')
    expect(oQueCortar(conferirObservacao('Rotina', 'Texto.'))).toBeNull()
  })

  it('texto só de espaços não é escrita começada', () => {
    expect(temTextoNaoGuardado('  ', '\n')).toBe(false)
    expect(temTextoNaoGuardado('Rotina', '')).toBe(true)
  })
})

describe('as datas da tela', () => {
  const agora = new Date(2026, 10, 28, 10, 30)
  const em = (mes: number, dia: number, h: number, m: number, ano = 2026) => new Date(ano, mes - 1, dia, h, m).toISOString()

  it('"hoje" para o que é de hoje; dia e mês no resto do ano; o ano só quando é outro', () => {
    expect(hora(em(11, 28, 7, 5))).toBe('7h05')
    expect(quandoChegou(em(11, 28, 7, 40), agora)).toBe('hoje às 7h40')
    expect(quandoChegou(em(11, 24, 18, 20), agora)).toBe('24/11 às 18h20')
    expect(quandoChegou(em(12, 30, 18, 20, 2025), agora)).toBe('30/12/2025 às 18h20')
    expect(quandoMarcou(em(11, 28, 8, 12), agora)).toBe('hoje às 8h12')
    expect(quandoMarcou(em(11, 25, 7, 55), agora)).toBe('em 25/11 às 7h55')
    expect(diaDaObservacao(em(11, 28, 10, 5), agora)).toBe('hoje, 10h05')
    expect(diaDaObservacao(em(11, 26, 16, 0), agora)).toBe('26/11')
    expect(dataNoFio(em(11, 28, 10, 5), agora)).toEqual({ principal: '28 nov', apoio: 'hoje, 10h05' })
    expect(dataNoFio(em(11, 5, 16, 0), agora)).toEqual({ principal: '05 nov', apoio: '2026' })
  })
})

describe('a observação que pode ter sido guardada numa tentativa sem resposta', () => {
  const desde = Date.parse('2026-11-28T13:05:00.000Z')
  const pedido = { tema: 'Recreio', texto: 'Brincou de pega-pega e voltou calmo.', desde }
  const observacao = (parcial: Partial<{ id: string; daMinhaConta: boolean; tema: string; texto: string; criadaEm: string }>) => ({
    id: 'o1',
    daMinhaConta: true,
    tema: 'Recreio',
    texto: 'Brincou de pega-pega e voltou calmo.',
    criadaEm: '2026-11-28T13:05:02.000Z',
    ...parcial,
  })

  it('acha a da própria conta, com o mesmo tema e texto, guardada depois da tentativa', () => {
    expect(acharGuardada([observacao({})], pedido)?.id).toBe('o1')
    // O relógio do back pode estar um pouco atrás do desta máquina.
    expect(acharGuardada([observacao({ criadaEm: new Date(desde - FOLGA_DO_RELOGIO_MS + 1000).toISOString() })], pedido)).not.toBeNull()
  })

  it('não confunde com outra observação: de outra conta, com outro texto ou de antes', () => {
    expect(acharGuardada([observacao({ daMinhaConta: false })], pedido)).toBeNull()
    expect(acharGuardada([observacao({ texto: 'Outro texto.' })], pedido)).toBeNull()
    expect(acharGuardada([observacao({ tema: 'Rotina' })], pedido)).toBeNull()
    expect(acharGuardada([observacao({ criadaEm: '2026-11-27T13:05:00.000Z' })], pedido)).toBeNull()
    expect(acharGuardada([], pedido)).toBeNull()
  })
})

describe('o que as duas telas dividem', () => {
  it('lê do histórico a observação guardada e ignora o resto', () => {
    expect(lerGuardada({ observacaoGuardada: { id: 'b1', em: '2026-11-28T13:05:00.000Z' } })).toEqual({
      id: 'b1',
      em: '2026-11-28T13:05:00.000Z',
    })
    expect(lerGuardada(null)).toBeNull()
    expect(lerGuardada({ de: '/c/x' })).toBeNull()
    expect(lerGuardada({ observacaoGuardada: { id: 1 } })).toBeNull()
  })
})
