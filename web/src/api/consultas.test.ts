// @vitest-environment jsdom
// As consultas com a porta e o cliente de verdade, e um fetch falso no lugar da rede: o que cada gancho pede, o que
// faz quando a rota LACUNA não existe (back de hoje), e quando o documento em andamento é consultado de novo.
import { act, renderHook, waitFor } from '@testing-library/react'
import { createElement, type ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { aoSair, limparAoSair } from './aoSair.ts'
import { criarCliente } from './cliente.ts'
import { enviadosNestaAba } from './enviadosNestaAba.ts'
import {
  ProvedorDosDados,
  chaves,
  novoClienteDeConsultas,
  useConfirmarLaudo,
  useDecidir,
  useDescartarLaudo,
  useDocumento,
  useEntrarPeloLink,
  useEnviarDocumento,
  useEu,
  useLeituras,
  useLinhaDoTempo,
  useSair,
  useSeries,
} from './consultas.ts'
import { criarPorta } from './http.ts'

const CRIANCA = '01926a00-0000-7000-8000-0000000000c1'
const DOC = '01926a00-0000-7000-8000-0000000000d2'

type Resposta = { status: number; corpo?: unknown }
type Rotas = Record<string, Resposta | ((pedidos: number) => Resposta)>

/** Um back de mentira: "METODO /caminho" para a resposta. Guarda cada pedido feito. */
function backFalso(rotas: Rotas) {
  const pedidos: string[] = []
  const corpos: string[] = []
  const buscar = async (entrada: RequestInfo | URL, inicio?: RequestInit): Promise<Response> => {
    const caminho = String(entrada).replace(/^\/api\/v1/, '').replace(/\?.*$/, '')
    const chave = `${inicio?.method ?? 'GET'} ${caminho}`
    pedidos.push(chave)
    if (typeof inicio?.body === 'string') corpos.push(`${chave} ${inicio.body}`)
    const definida = rotas[chave]
    const vezes = pedidos.filter((p) => p === chave).length
    const resposta = typeof definida === 'function' ? definida(vezes) : definida
    // Rota que não existe neste back: o 404 do roteamento, sem código próprio.
    const { status, corpo } = resposta ?? { status: 404, corpo: { type: 'https://tools.ietf.org/html/rfc9110#section-15.5.5', title: 'Not Found', status: 404 } }
    return new Response(corpo === undefined ? null : JSON.stringify(corpo), {
      status,
      headers: { 'content-type': status >= 400 ? 'application/problem+json' : 'application/json' },
    })
  }
  const cliente = criarCliente(criarPorta({ buscar }))
  const consultas = novoClienteDeConsultas()
  const embrulho = ({ children }: { children?: ReactNode }) => createElement(ProvedorDosDados, { cliente, consultas }, children)
  return { pedidos, corpos, embrulho, consultas }
}

function documento(status: string, paginas: { numero: number; estado: string; confirmada: boolean }[]) {
  return {
    documentId: DOC,
    status,
    recusa: null,
    totalDePaginas: paginas.length,
    paginas,
    cabecalho: null,
    enviadoEm: '2026-11-27T14:32:00.000Z',
  }
}

const LEITURAS_DE_DUAS_PAGINAS = {
  nomeConfere: true,
  dataColeta: { valor: '2024-03-19', situacao: 'aceitar', motivos: [] },
  paginas: [
    { numero: 1, estado: 'pronta', confirmada: false, itens: [] },
    { numero: 2, estado: 'pronta', confirmada: false, itens: [] },
  ],
}

afterEach(() => {
  vi.useRealTimers()
  Reflect.deleteProperty(document, 'visibilityState')
  // O que a aba guarda fora do cache (unidades descobertas, séries pedidas, enviados) não passa de um teste ao outro.
  limparAoSair()
})

describe('quem sou eu', () => {
  it('back de hoje: sem a rota /me, confere a sessão pela lista de crianças e ninguém é "você"', async () => {
    const { pedidos, embrulho } = backFalso({ 'GET /me/children': { status: 200, corpo: { items: [], nextCursor: null } } })
    const { result } = renderHook(() => useEu(), { wrapper: embrulho })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(result.current.data).toEqual({ id: null, nome: null, tipoDeConta: null, verificado: false })
    expect(pedidos).toEqual(['GET /me', 'GET /me/children'])
  })

  it('sem sessão: erro sem_sessao nos dois backs', async () => {
    const { embrulho } = backFalso({ 'GET /me/children': { status: 401 } })
    const { result } = renderHook(() => useEu(), { wrapper: embrulho })
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.error?.tipo).toBe('sem_sessao')
  })
})

describe('confirmar o laudo', () => {
  it('back corrigido: uma confirmação só, para o laudo inteiro', async () => {
    const { pedidos, embrulho } = backFalso({ [`POST /documents/${DOC}/confirm`]: { status: 201, corpo: { resultados: 22 } } })
    const { result } = renderHook(() => useConfirmarLaudo(), { wrapper: embrulho })
    let resposta: { resultados: number } | undefined
    await act(async () => {
      resposta = await result.current.mutateAsync({ childId: CRIANCA, documentId: DOC })
    })
    expect(resposta).toEqual({ resultados: 22 })
    expect(pedidos.filter((p) => p.startsWith('POST'))).toEqual([`POST /documents/${DOC}/confirm`])
  })

  it('back de hoje: sem a rota, confirma cada página lida no mesmo clique, com a data quando há', async () => {
    const { pedidos, corpos, embrulho } = backFalso({
      [`GET /documents/${DOC}/readings`]: { status: 200, corpo: LEITURAS_DE_DUAS_PAGINAS },
      [`POST /documents/${DOC}/pages/1/confirm`]: { status: 201, corpo: { resultados: 16 } },
      [`POST /documents/${DOC}/pages/2/confirm`]: { status: 201, corpo: { resultados: 6 } },
    })
    const { result } = renderHook(() => useConfirmarLaudo(), { wrapper: embrulho })
    let resposta: { resultados: number } | undefined
    await act(async () => {
      resposta = await result.current.mutateAsync({ childId: CRIANCA, documentId: DOC, dataColeta: '2024-03-19' })
    })
    expect(resposta).toEqual({ resultados: 22 })
    expect(pedidos.filter((p) => p.startsWith('POST'))).toEqual([
      `POST /documents/${DOC}/confirm`,
      `POST /documents/${DOC}/pages/1/confirm`,
      `POST /documents/${DOC}/pages/2/confirm`,
    ])
    expect(corpos).toEqual([
      `POST /documents/${DOC}/confirm {"dataColeta":"2024-03-19"}`,
      `POST /documents/${DOC}/pages/1/confirm {"dataColeta":"2024-03-19"}`,
      `POST /documents/${DOC}/pages/2/confirm {"dataColeta":"2024-03-19"}`,
    ])
  })

  it('o 404 do próprio back (não encontrado) não cai no caminho de hoje', async () => {
    const { pedidos, embrulho } = backFalso({
      [`POST /documents/${DOC}/confirm`]: { status: 404, corpo: { type: 'https://sanduleak.local/erros/nao_encontrado', title: 'Não encontrado.', status: 404 } },
    })
    const { result } = renderHook(() => useConfirmarLaudo(), { wrapper: embrulho })
    await act(async () => {
      await expect(result.current.mutateAsync({ childId: CRIANCA, documentId: DOC })).rejects.toMatchObject({ codigo: 'nao_encontrado' })
    })
    expect(pedidos.filter((p) => p.startsWith('POST'))).toHaveLength(1)
  })
})

describe('documento em andamento', () => {
  it('consulta de novo enquanto a leitura anda e para quando ela termina', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { pedidos, embrulho } = backFalso({
      [`GET /documents/${DOC}`]: (vez) =>
        vez < 3
          ? { status: 200, corpo: documento('lendo', [{ numero: 1, estado: 'lendo', confirmada: false }]) }
          : { status: 200, corpo: documento('aguardando_conferencia', [{ numero: 1, estado: 'pronta', confirmada: false }]) },
      'GET /me/children': { status: 200, corpo: { items: [], nextCursor: null } },
    })
    const { result } = renderHook(() => useDocumento(DOC), { wrapper: embrulho })
    await waitFor(() => expect(result.current.data?.status).toBe('lendo'))
    expect(result.current.espera).toBe('consultando')
    await act(() => vi.advanceTimersByTimeAsync(2_100))
    await act(() => vi.advanceTimersByTimeAsync(2_100))
    await waitFor(() => expect(result.current.data?.status).toBe('aguardando_conferencia'))
    expect(result.current.espera).toBe('terminou')
    const consultas = pedidos.filter((p) => p === `GET /documents/${DOC}`).length
    await act(() => vi.advanceTimersByTimeAsync(20_000))
    expect(pedidos.filter((p) => p === `GET /documents/${DOC}`)).toHaveLength(consultas)
    expect(consultas).toBe(3)
  })
})

describe('linha do tempo', () => {
  it('junta as páginas pedidas com "carregar mais", uma leitura por página', async () => {
    const registro = (n: number) => ({
      tipo: 'exame',
      status: 'conferido',
      data: `2026-11-2${n}T12:00:00.000Z`,
      autor: null,
      verificado: false,
      documentId: `01926a00-0000-7000-8000-00000000000${n}`,
      dataInformada: null,
      tipoInformado: null,
    })
    const { pedidos, embrulho } = backFalso({
      [`GET /children/${CRIANCA}/timeline`]: (vez) =>
        vez === 1 ? { status: 200, corpo: { items: [registro(1)], nextCursor: 'mais' } } : { status: 200, corpo: { items: [registro(2)], nextCursor: null } },
      'GET /me/children': { status: 200, corpo: { items: [], nextCursor: null } },
    })
    const { result } = renderHook(() => useLinhaDoTempo(CRIANCA), { wrapper: embrulho })
    await waitFor(() => expect(result.current.data?.registros).toHaveLength(1))
    expect(result.current.data?.temMais).toBe(true)
    act(() => result.current.carregarMais())
    await waitFor(() => expect(result.current.data?.registros).toHaveLength(2))
    expect(result.current.data?.temMais).toBe(false)
    expect(pedidos.filter((p) => p.includes('/timeline'))).toHaveLength(2)
  })
})

// ---------------------------------------------------------------------------------------------
// Os backs vivos de 29/11/2026: o da dev (d4f1cdb) e o da demonstração (origin/arthur-correcoes-back)
// ---------------------------------------------------------------------------------------------

const FAMILIA_ID = '01926a00-0000-7000-8000-000000000001'
const ITEM = '01926a00-0000-7000-8000-0000000000f1'

function minhasCriancas(perfil: string) {
  return {
    status: 200,
    corpo: { items: [{ childId: CRIANCA, nome: 'Benício Pedrassi Ervedal', perfil, nivel: perfil === 'responsavel' ? null : 'essencial', vinculo: null }], nextCursor: null },
  }
}

/** A hemoglobina glicada barrada, como o back da dev manda: sem valor padrão e sem unidade padrão. */
function leituraBarrada(unidadePadrao: string | null = null) {
  return {
    nomeConfere: true,
    dataColeta: { valor: '2024-03-19', situacao: 'aceitar', motivos: [] },
    paginas: [
      {
        numero: 1,
        estado: 'pronta',
        confirmada: false,
        itens: [
          {
            readingId: ITEM,
            ordem: 1,
            impresso: { exame: 'HEMOGLOBINA GLICADA (HbA1c)', valor: '5,1', unidade: '%', referencia: '4,0 a 5,6 %' },
            exameId: 'hemoglobina_glicada',
            exameNome: 'Hemoglobina glicada (HbA1c)',
            valor: 51,
            unidade: '%',
            valorPadrao: null,
            unidadePadrao,
            situacao: 'confirmar',
            motivos: ['fora_da_faixa_plausivel'],
            decisao: null,
            valorCorrigido: null,
          },
        ],
      },
    ],
  }
}

const SERIE_SEM_PONTO = { status: 200, corpo: { exameId: 'hemoglobina_glicada', nome: 'Hemoglobina glicada (HbA1c)', unidade: '%', casasDecimais: 1, pontos: [] } }
const EU_FAMILIA = { status: 200, corpo: { userId: FAMILIA_ID, tipoDeConta: 'responsavel', nome: null, verificado: false } }

describe('decidir com a unidade (d4f1cdb)', () => {
  it('o item barrado ganha a unidade do catálogo pela série; a decisão leva unidadeCorrigida', async () => {
    const { pedidos, corpos, embrulho } = backFalso({
      'GET /me': EU_FAMILIA,
      'GET /me/children': minhasCriancas('responsavel'),
      [`GET /documents/${DOC}/readings`]: { status: 200, corpo: leituraBarrada() },
      [`GET /children/${CRIANCA}/exams/hemoglobina_glicada/series`]: SERIE_SEM_PONTO,
      [`POST /readings/${ITEM}/decision`]: { status: 204 },
    })
    const { result } = renderHook(() => ({ leituras: useLeituras(DOC, CRIANCA), decidir: useDecidir() }), { wrapper: embrulho })
    await waitFor(() => expect(result.current.leituras.data?.emDuvida[0]?.unidadeGuardada).toBe('%'))
    await act(() => result.current.decidir.mutateAsync({ documentId: DOC, itemId: ITEM, decisao: 'corrigido', valorCorrigido: 5.1 }))
    await act(() =>
      result.current.decidir.mutateAsync({ documentId: DOC, itemId: ITEM, decisao: 'corrigido', valorCorrigido: 5.2, unidadeCorrigida: '%' }),
    )
    await act(() => result.current.decidir.mutateAsync({ documentId: DOC, itemId: ITEM, decisao: 'nao_e_exame' }))
    expect(corpos.filter((c) => c.startsWith('POST /readings'))).toEqual([
      `POST /readings/${ITEM}/decision {"decisao":"corrigido","valorCorrigido":5.1,"unidadeCorrigida":"%"}`,
      `POST /readings/${ITEM}/decision {"decisao":"corrigido","valorCorrigido":5.2,"unidadeCorrigida":"%"}`,
      `POST /readings/${ITEM}/decision {"decisao":"nao_e_exame"}`,
    ])
    // Cada leitura vira uma linha no registro da família: com sucesso, nem as leituras nem a série são lidas de novo.
    expect(pedidos.filter((p) => p === `GET /documents/${DOC}/readings`)).toHaveLength(1)
    expect(pedidos.filter((p) => p.endsWith('/series'))).toHaveLength(1)
    await waitFor(() => expect(result.current.leituras.data?.emDuvida[0]?.decisao).toBe('nao_e_exame'))
  })

  it('400 da unidade (back da dev): a decisão volta ao que era e as leituras são lidas de novo', async () => {
    const { pedidos, embrulho } = backFalso({
      'GET /me': EU_FAMILIA,
      'GET /me/children': minhasCriancas('responsavel'),
      [`GET /documents/${DOC}/readings`]: { status: 200, corpo: leituraBarrada() },
      [`GET /children/${CRIANCA}/exams/hemoglobina_glicada/series`]: SERIE_SEM_PONTO,
      [`POST /readings/${ITEM}/decision`]: {
        status: 400,
        corpo: { type: 'https://sanduleak.local/erros/decisao_invalida', title: 'Informe a unidade em que está digitando o valor corrigido.', status: 400 },
      },
    })
    const { result } = renderHook(() => ({ leituras: useLeituras(DOC, CRIANCA), decidir: useDecidir() }), { wrapper: embrulho })
    await waitFor(() => expect(result.current.leituras.isSuccess).toBe(true))
    await act(async () => {
      await expect(
        result.current.decidir.mutateAsync({ documentId: DOC, itemId: ITEM, decisao: 'corrigido', valorCorrigido: 5.1, unidadeCorrigida: null }),
      ).rejects.toMatchObject({ tipo: 'recusado', codigo: 'decisao_invalida' })
    })
    expect(result.current.leituras.data?.emDuvida[0]?.decisao).toBeNull()
    await waitFor(() => expect(pedidos.filter((p) => p === `GET /documents/${DOC}/readings`)).toHaveLength(2))
  })

  it('back da demonstração: o item já traz a unidade (R4-1) e nada mais é pedido', async () => {
    const { pedidos, embrulho } = backFalso({
      'GET /me/children': minhasCriancas('responsavel'),
      [`GET /documents/${DOC}/readings`]: { status: 200, corpo: leituraBarrada('%') },
    })
    const { result } = renderHook(() => useLeituras(DOC, CRIANCA), { wrapper: embrulho })
    await waitFor(() => expect(result.current.data?.emDuvida[0]?.unidadeGuardada).toBe('%'))
    expect(pedidos.filter((p) => p.includes('/exams'))).toEqual([])
  })

  it('quem não vê as curvas não pede a série: o pedido negado entraria no registro da família', async () => {
    const { pedidos, embrulho } = backFalso({
      'GET /me/children': minhasCriancas('profissional_essencial'),
      [`GET /documents/${DOC}/readings`]: { status: 200, corpo: leituraBarrada() },
    })
    const { result } = renderHook(() => useLeituras(DOC, CRIANCA), { wrapper: embrulho })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(result.current.data?.emDuvida[0]?.unidadeGuardada).toBeNull()
    expect(pedidos.filter((p) => p.includes('/exams'))).toEqual([])
  })
})

describe('documento em leitura com a aba fora de vista (I5)', () => {
  it('7 minutos oculta não viram "nada mudou": nada é consultado, e na volta consulta antes de concluir', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let visibilidade = 'visible'
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibilidade })
    const mudarAba = (estado: string) =>
      act(() => {
        visibilidade = estado
        document.dispatchEvent(new Event('visibilitychange'))
      })
    const { pedidos, embrulho } = backFalso({
      [`GET /documents/${DOC}`]: { status: 200, corpo: documento('lendo', [{ numero: 1, estado: 'lendo', confirmada: false }]) },
      'GET /me/children': { status: 200, corpo: { items: [], nextCursor: null } },
    })
    const consultasAoDocumento = () => pedidos.filter((p) => p === `GET /documents/${DOC}`).length
    const { result } = renderHook(() => useDocumento(DOC), { wrapper: embrulho })
    await waitFor(() => expect(result.current.data?.status).toBe('lendo'))

    mudarAba('hidden')
    expect(result.current.espera).toBe('aba_oculta')
    const antes = consultasAoDocumento()
    await act(() => vi.advanceTimersByTimeAsync(7 * 60_000))
    expect(consultasAoDocumento()).toBe(antes)
    expect(result.current.espera).toBe('aba_oculta')

    mudarAba('visible')
    expect(result.current.espera).toBe('consultando')
    await waitFor(() => expect(consultasAoDocumento()).toBe(antes + 1))
    expect(result.current.espera).toBe('consultando')
  })

  it('documento que deixa de existir (descartado em outra aba) para de ser consultado', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { pedidos, embrulho } = backFalso({
      [`GET /documents/${DOC}`]: (vez) =>
        vez === 1
          ? { status: 200, corpo: documento('lendo', [{ numero: 1, estado: 'lendo', confirmada: false }]) }
          : { status: 404, corpo: { type: 'https://sanduleak.local/erros/nao_encontrado', title: 'Não encontrado.', status: 404 } },
      'GET /me/children': { status: 200, corpo: { items: [], nextCursor: null } },
    })
    const { result } = renderHook(() => useDocumento(DOC), { wrapper: embrulho })
    await waitFor(() => expect(result.current.data?.status).toBe('lendo'))
    // A tela lê o erro: só assim o resultado acompanhado pelo TanStack Query redesenha quando ele chega.
    expect(result.current.isError).toBe(false)
    await act(() => vi.advanceTimersByTimeAsync(2_100))
    await waitFor(() => expect(result.current.error?.tipo).toBe('nao_encontrado'))
    await act(() => vi.advanceTimersByTimeAsync(30_000))
    expect(pedidos.filter((p) => p === `GET /documents/${DOC}`)).toHaveLength(2)
  })
})

describe('sair, 401 e o que a conta deixa na aba (I7)', () => {
  it('401: a camada de dados só avisa; a limpeza é de encerrarNaAba (src/main.tsx), uma vez, sem laço', async () => {
    const limpar = vi.fn()
    const desfazer = aoSair(limpar)
    const perdeu = vi.fn()
    const buscar = async () => new Response(null, { status: 401 })
    const cliente = criarCliente(criarPorta({ buscar }))
    const consultas = novoClienteDeConsultas({ aoPerderASessao: perdeu })
    const embrulho = ({ children }: { children?: ReactNode }) => createElement(ProvedorDosDados, { cliente, consultas }, children)
    const { result } = renderHook(() => useEu(), { wrapper: embrulho })
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(perdeu).toHaveBeenCalled()
    expect(limpar).not.toHaveBeenCalled()
    desfazer()
  })

  it('sair é só o pedido: nada some antes da hora, nem quando a rede falha (a tela diz que não saiu)', async () => {
    const limpar = vi.fn()
    const desfazer = aoSair(limpar)
    const { embrulho, consultas } = backFalso({ 'POST /auth/logout': (vez) => (vez === 1 ? { status: 503 } : { status: 204 }) })
    consultas.setQueryData(chaves.criancas(), [])
    const { result } = renderHook(() => useSair(), { wrapper: embrulho })
    await act(async () => {
      await expect(result.current.mutateAsync()).rejects.toMatchObject({ tipo: 'leitor' })
    })
    expect(consultas.getQueryData(chaves.criancas())).toEqual([])
    await act(() => result.current.mutateAsync())
    expect(consultas.getQueryData(chaves.criancas())).toEqual([])
    expect(limpar).not.toHaveBeenCalled()
    desfazer()
  })

  it('descartar tira o documento da memória e libera a imagem das páginas', async () => {
    const revogar = vi.fn()
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, writable: true, value: revogar })
    const { embrulho, consultas } = backFalso({ [`POST /documents/${DOC}/discard`]: { status: 204 } })
    consultas.setQueryData(chaves.pagina(DOC, 1), 'blob:pagina-1')
    consultas.setQueryData(chaves.documento(DOC), documento('aguardando_conferencia', []))
    const { result } = renderHook(() => useDescartarLaudo(), { wrapper: embrulho })
    await act(() => result.current.mutateAsync({ childId: CRIANCA, documentId: DOC }))
    expect(revogar).toHaveBeenCalledWith('blob:pagina-1')
    expect(consultas.getQueryData(chaves.documento(DOC))).toBeUndefined()
  })
})

describe('várias séries numa leitura (d4f1cdb)', () => {
  it('no back sem a rota (o da demonstração) vem nulo; no da dev, as séries adaptadas', async () => {
    const semRota = backFalso({ 'GET /me/children': minhasCriancas('responsavel') })
    const { result: nada } = renderHook(() => useSeries(CRIANCA), { wrapper: semRota.embrulho })
    await waitFor(() => expect(nada.current.isSuccess).toBe(true))
    expect(nada.current.data).toBeNull()

    const comRota = backFalso({
      'GET /me/children': minhasCriancas('responsavel'),
      [`GET /children/${CRIANCA}/exams/series`]: { status: 200, corpo: { series: [SERIE_SEM_PONTO.corpo] } },
    })
    const { result } = renderHook(() => useSeries(CRIANCA, ['hemoglobina_glicada']), { wrapper: comRota.embrulho })
    await waitFor(() => expect(result.current.data?.map((s) => s.exameId)).toEqual(['hemoglobina_glicada']))
  })
})

// ---------------------------------------------------------------------------------------------
// Segunda leva da revisão (r1): desfazer por item, uma leitura por exame, entrada, enviados por esta aba
// ---------------------------------------------------------------------------------------------

const X = '01926a00-0000-7000-8000-0000000000f7'
const Y = '01926a00-0000-7000-8000-0000000000f8'

/** Dois valores já decididos (X 5,1 e Y 100), como o back tem. */
function duasDecisoes() {
  const item = (readingId: string, ordem: number, valorCorrigido: number) => ({
    ...leituraBarrada('%').paginas[0]!.itens[0]!,
    readingId,
    ordem,
    decisao: 'corrigido',
    valorCorrigido,
  })
  const base = leituraBarrada('%')
  return { ...base, paginas: [{ ...base.paginas[0]!, itens: [item(X, 1, 5.1), item(Y, 2, 100)] }] }
}

describe('desfazer a decisão que falhou (achado 6)', () => {
  it('duas decisões que falham juntas deixam a memória igual ao que o back tem, e as leituras ficam velhas', async () => {
    const { pedidos, embrulho, consultas } = backFalso({
      'GET /me/children': minhasCriancas('responsavel'),
      // A rede cai: as decisões e a releitura falham.
      [`GET /documents/${DOC}/readings`]: (vez) => (vez === 1 ? { status: 200, corpo: duasDecisoes() } : { status: 503 }),
      [`POST /readings/${X}/decision`]: { status: 503 },
      [`POST /readings/${Y}/decision`]: { status: 503 },
    })
    const { result } = renderHook(() => ({ leituras: useLeituras(DOC, CRIANCA), decidir: useDecidir() }), { wrapper: embrulho })
    await waitFor(() => expect(result.current.leituras.isSuccess).toBe(true))
    await act(async () => {
      const a = result.current.decidir.mutateAsync({ documentId: DOC, itemId: X, decisao: 'corrigido', valorCorrigido: 5.2 })
      const b = result.current.decidir.mutateAsync({ documentId: DOC, itemId: Y, decisao: 'corrigido', valorCorrigido: 110 })
      await Promise.allSettled([a, b])
    })
    const guardado = consultas.getQueryData<{ bruto: { paginas: { itens: { readingId: string; valorCorrigido: number | null }[] }[] } }>(chaves.leituras(DOC))
    expect(guardado?.bruto.paginas[0]?.itens.map((i) => [i.readingId, i.valorCorrigido])).toEqual([
      [X, 5.1],
      [Y, 100],
    ])
    await waitFor(() => expect(pedidos.filter((p) => p === `GET /documents/${DOC}/readings`).length).toBeGreaterThan(1))
  })
})

describe('a unidade que falta: uma leitura por exame por laudo, no máximo (achado 12)', () => {
  it('a série que falhou não é pedida de novo na releitura; a unidade descoberta vale para o laudo seguinte', async () => {
    const { pedidos, embrulho, consultas } = backFalso({
      'GET /me/children': minhasCriancas('responsavel'),
      [`GET /documents/${DOC}/readings`]: { status: 200, corpo: leituraBarrada() },
      [`GET /children/${CRIANCA}/exams/hemoglobina_glicada/series`]: (vez) => (vez === 1 ? { status: 503 } : SERIE_SEM_PONTO),
    })
    const { result } = renderHook(() => useLeituras(DOC, CRIANCA), { wrapper: embrulho })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(result.current.data?.emDuvida[0]?.unidadeGuardada).toBeNull()
    await act(() => consultas.invalidateQueries({ queryKey: chaves.leituras(DOC) }))
    await waitFor(() => expect(pedidos.filter((p) => p === `GET /documents/${DOC}/readings`)).toHaveLength(2))
    expect(pedidos.filter((p) => p.endsWith('/series'))).toHaveLength(1)
  })

  it('a lista de exames na memória dá a unidade sem pedir nada', async () => {
    const { pedidos, embrulho, consultas } = backFalso({
      'GET /me/children': minhasCriancas('responsavel'),
      [`GET /documents/${DOC}/readings`]: { status: 200, corpo: leituraBarrada() },
    })
    consultas.setQueryData(chaves.exames(CRIANCA), {
      items: [{ exameId: 'hemoglobina_glicada', nome: 'Hemoglobina glicada (HbA1c)', grupo: 'bioquimica', unidade: '%', ultimo: { valor: 5.4, dataColeta: '2024-08-12' } }],
    })
    const { result } = renderHook(() => useLeituras(DOC, CRIANCA), { wrapper: embrulho })
    await waitFor(() => expect(result.current.data?.emDuvida[0]?.unidadeGuardada).toBe('%'))
    expect(pedidos.filter((p) => p.includes('/exams'))).toEqual([])
  })
})

describe('entrar e enviar', () => {
  it('a entrada limpa uma vez o que a conta anterior deixou: as limpezas de aoSair e a memória das consultas', async () => {
    const limpar = vi.fn()
    const desfazer = aoSair(limpar)
    const { embrulho, consultas } = backFalso({ 'POST /auth/link/confirm': { status: 204 } })
    consultas.setQueryData(chaves.criancas(), [])
    const { result } = renderHook(() => useEntrarPeloLink(), { wrapper: embrulho })
    await act(() => result.current.mutateAsync({ token: 'token-ficticio' }))
    expect(limpar).toHaveBeenCalledTimes(1)
    expect(consultas.getQueryData(chaves.criancas())).toBeUndefined()
    desfazer()
  })

  it('o documento enviado por esta aba é "enviado por você" e abre o papel no back que não diz (achado 3)', async () => {
    const { embrulho } = backFalso({
      'GET /me/children': minhasCriancas('profissional_tudo'),
      [`POST /children/${CRIANCA}/documents`]: { status: 202, corpo: { documentId: DOC, status: 'recebido' } },
      [`GET /documents/${DOC}`]: { status: 200, corpo: documento('aguardando_conferencia', [{ numero: 1, estado: 'pronta', confirmada: false }]) },
    })
    // Como na tela: o envio termina e só então a tela do laudo passa a acompanhar o documento.
    const { result: envio } = renderHook(() => useEnviarDocumento(), { wrapper: embrulho })
    await act(() => envio.current.mutateAsync({ childId: CRIANCA, arquivo: new Blob(['%PDF-1.4']) }))
    const { result } = renderHook(() => useDocumento(DOC, CRIANCA), { wrapper: embrulho })
    await waitFor(() => expect(result.current.data).toMatchObject({ enviadoPorVoce: true, podeAbrir: true }))
    expect(enviadosNestaAba.has(DOC)).toBe(true)
    // Some com a conta.
    limparAoSair()
    expect(enviadosNestaAba.has(DOC)).toBe(false)
  })
})
