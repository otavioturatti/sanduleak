// @vitest-environment jsdom
// O acompanhamento das decisões da conferência: cada pedido até o back responder. É o que segura "Confirmar laudo"
// (C2: "Mudar" e Enter seguidos de "Confirmar laudo"; decisão que falha) e o que manda a unidade em toda correção (I1).
// O pedido ao back é trocado por uma promessa que o teste resolve na hora que quiser.
import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ErroDaApi } from '../../api/erros.ts'
import type { ItemDaConferencia } from '../../api/modelos.ts'
import { useDecisoes, useReleitura, type BuscaDasLeituras } from './decisoes.ts'

interface Pedido {
  variaveis: Record<string, unknown>
  aceitar: () => void
  recusar: (erro: unknown) => void
}

const pedidos: Pedido[] = []

vi.mock('../../api/consultas.ts', () => ({
  useDecidir: () => ({
    mutateAsync: (variaveis: Record<string, unknown>) =>
      new Promise<void>((aceitar, recusar) => {
        pedidos.push({ variaveis, aceitar: () => aceitar(), recusar })
      }),
  }),
}))

function item(id: string, mais: Partial<ItemDaConferencia> = {}): ItemDaConferencia {
  return {
    id,
    pagina: 1,
    ordem: 1,
    nome: 'Hemoglobina glicada (HbA1c)',
    nomeReconhecido: true,
    impresso: { exame: 'HEMOGLOBINA GLICADA (HbA1c)', valor: '51', unidade: '%', referencia: null },
    valorLido: 51,
    unidadeLida: '%',
    emDuvida: true,
    motivos: ['fora_da_faixa_plausivel'],
    decisoesPossiveis: ['corrigido', 'nao_e_exame'],
    decisao: 'certo',
    valorCorrigido: null,
    faltaDecidir: false,
    valorQueEntra: 51,
    unidadeGuardada: '%',
    unidadeDoCampo: '%',
    fatorDoPapel: 1,
    casasDecimais: 1,
    decididaPor: null,
    ...mais,
  }
}

const QUEDA = new ErroDaApi('rede', 0, null, 'decidir')

beforeEach(() => {
  pedidos.length = 0
})

describe('as decisões da conferência', () => {
  it('"Mudar" e Enter: enquanto a decisão viaja, ela conta como a caminho; só a volta do back libera', async () => {
    const { result } = renderHook(() => useDecisoes('doc'))
    let guardou: Promise<boolean> | undefined
    act(() => {
      guardou = result.current.guardar(item('hb'), 'corrigido', 5.1)
    })
    expect(result.current.aCaminho).toBe(1)
    expect(result.current.guardando('hb')).toBe(true)
    expect(result.current.naoGuardados).toEqual([])

    await act(async () => {
      pedidos[0]?.aceitar()
      await guardou
    })
    await expect(guardou).resolves.toBe(true)
    expect(result.current.aCaminho).toBe(0)
    expect(result.current.guardando('hb')).toBe(false)
  })

  it('toda correção vai com a unidade de Exames; "não é exame" vai sem valor e sem unidade', () => {
    const { result } = renderHook(() => useDecisoes('doc'))
    act(() => {
      void result.current.guardar(item('plq', { unidadeGuardada: '/mm³', unidadeDoCampo: 'x10³/µL', fatorDoPapel: 1000 }), 'corrigido', 323_000)
      void result.current.guardar(item('gama'), 'nao_e_exame')
    })
    expect(pedidos.map((p) => p.variaveis)).toEqual([
      { documentId: 'doc', itemId: 'plq', decisao: 'corrigido', valorCorrigido: 323_000, unidadeCorrigida: '/mm³' },
      { documentId: 'doc', itemId: 'gama', decisao: 'nao_e_exame', valorCorrigido: undefined, unidadeCorrigida: undefined },
    ])
  })

  it('a decisão que falha fica como não guardada até ser refeita', async () => {
    const { result } = renderHook(() => useDecisoes('doc'))
    let guardou: Promise<boolean> | undefined
    act(() => {
      guardou = result.current.guardar(item('hb'), 'corrigido', 5.1)
    })
    await act(async () => {
      pedidos[0]?.recusar(QUEDA)
      await guardou
    })
    await expect(guardou).resolves.toBe(false)
    expect(result.current.aCaminho).toBe(0)
    expect(result.current.naoGuardados).toHaveLength(1)
    expect(result.current.falhaDe('hb')).toBe(QUEDA)

    // Tentar de novo: a falha sai na hora em que o pedido sai, e o back aceita.
    let deNovo: Promise<boolean> | undefined
    act(() => {
      deNovo = result.current.guardar(item('hb'), 'corrigido', 5.1)
    })
    expect(result.current.naoGuardados).toEqual([])
    await act(async () => {
      pedidos[1]?.aceitar()
      await deNovo
    })
    expect(result.current.naoGuardados).toEqual([])
  })

  it('quem desiste de mudar tira a falha (a tela volta ao que o back tem)', async () => {
    const { result } = renderHook(() => useDecisoes('doc'))
    let guardou: Promise<boolean> | undefined
    act(() => {
      guardou = result.current.guardar(item('col'), 'corrigido', 165)
    })
    await act(async () => {
      pedidos[0]?.recusar(QUEDA)
      await guardou
    })
    expect(result.current.naoGuardados).toHaveLength(1)
    act(() => result.current.esquecerFalha('col'))
    expect(result.current.naoGuardados).toEqual([])
  })

  it('a falha de uma decisão não some quando outra começa antes (dois itens em sequência)', async () => {
    const { result } = renderHook(() => useDecisoes('doc'))
    let primeira: Promise<boolean> | undefined
    let segunda: Promise<boolean> | undefined
    act(() => {
      primeira = result.current.guardar(item('hb'), 'corrigido', 5.1)
      segunda = result.current.guardar(item('gama'), 'nao_e_exame')
    })
    expect(result.current.aCaminho).toBe(2)
    await act(async () => {
      pedidos[1]?.aceitar()
      await segunda
      pedidos[0]?.recusar(QUEDA)
      await primeira
    })
    expect(result.current.aCaminho).toBe(0)
    expect(result.current.falhaDe('hb')).toBe(QUEDA)
    expect(result.current.falhaDe('gama')).toBeNull()
    expect(result.current.naoGuardados).toEqual(['hb'])
  })

  it('no mesmo item, a resposta velha que falha não apaga a mais nova que deu certo', async () => {
    const { result } = renderHook(() => useDecisoes('doc'))
    let velha: Promise<boolean> | undefined
    let nova: Promise<boolean> | undefined
    act(() => {
      velha = result.current.guardar(item('hb'), 'corrigido', 5.2)
      nova = result.current.guardar(item('hb'), 'corrigido', 5.1)
    })
    expect(result.current.guardando('hb')).toBe(true)
    await act(async () => {
      pedidos[1]?.aceitar()
      await nova
    })
    // A velha ainda viaja: o item continua a caminho.
    expect(result.current.guardando('hb')).toBe(true)
    await act(async () => {
      pedidos[0]?.recusar(QUEDA)
      await velha
    })
    expect(result.current.guardando('hb')).toBe(false)
    expect(result.current.naoGuardados).toEqual([])
  })

  it('um erro que não é da API vira falha do servidor, sem quebrar a tela', async () => {
    const { result } = renderHook(() => useDecisoes('doc'))
    let guardou: Promise<boolean> | undefined
    act(() => {
      guardou = result.current.guardar(item('hb'), 'nao_e_exame')
    })
    await act(async () => {
      pedidos[0]?.recusar(new Error('inesperado'))
      await guardou
    })
    expect(result.current.falhaDe('hb')?.tipo).toBe('servidor')
  })
})

describe('desistir de um valor que falhou (J)', () => {
  function busca(mais: Partial<BuscaDasLeituras> = {}): BuscaDasLeituras {
    return { lidoEm: 1000, buscando: false, comErro: false, buscarDeNovo: vi.fn(), ...mais }
  }

  it('pede as leituras de novo e só solta quando uma resposta mais nova chega', () => {
    const buscarDeNovo = vi.fn()
    const { result, rerender } = renderHook((props: BuscaDasLeituras) => useReleitura(props), { initialProps: busca({ buscarDeNovo }) })
    expect(result.current.relendo).toBe(false)
    act(() => result.current.pedirReleitura())
    expect(result.current.relendo).toBe(true)
    expect(buscarDeNovo).toHaveBeenCalledTimes(1)
    // A busca anda: não pede de novo.
    rerender(busca({ buscarDeNovo, buscando: true }))
    expect(buscarDeNovo).toHaveBeenCalledTimes(1)
    // A resposta chega.
    rerender(busca({ buscarDeNovo, lidoEm: Date.now() + 1 }))
    expect(result.current.relendo).toBe(false)
  })

  it('se a busca foi interrompida, pede de novo; se falhou, espera o "Buscar de novo" do aviso', () => {
    const buscarDeNovo = vi.fn()
    const { result, rerender } = renderHook((props: BuscaDasLeituras) => useReleitura(props), { initialProps: busca({ buscarDeNovo }) })
    act(() => result.current.pedirReleitura())
    rerender(busca({ buscarDeNovo, buscando: true }))
    rerender(busca({ buscarDeNovo, buscando: false }))
    expect(buscarDeNovo).toHaveBeenCalledTimes(2)
    rerender(busca({ buscarDeNovo, comErro: true }))
    expect(buscarDeNovo).toHaveBeenCalledTimes(2)
    expect(result.current.relendo).toBe(true)
  })
})
