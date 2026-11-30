// As consultas das telas (TanStack Query): um gancho por leitura e um por escrita. As telas importam daqui (e os
// tipos de ./modelos.ts) e nunca chamam o cliente direto.
//
// Por que as consultas são econômicas: cada leitura permitida vira um evento no registro de acessos que a família
// vê. Então nada repete sozinho (sem nova tentativa, sem consulta ao voltar o foco), uma resposta vale por 5 minutos
// e cada escrita invalida só as leituras que mudou. Documento em andamento é a única consulta que se repete, e só
// enquanto a leitura anda e a aba está visível (src/dominio/envio/acompanhar.ts). A imagem de cada página é buscada
// uma vez. Nenhum gancho faz uma chamada por item de lista.
//
// Três backs vivos (29/11/2026): o da dev (d4f1cdb), o da demonstração (origin/arthur-correcoes-back) e o corrigido
// que o servidor falso imita com as lacunas. O que um back não tem (rota ou campo) cai num caminho de reserva: os
// adaptadores preenchem com o comportamento antigo, e as escritas que dependem de rota nova caem no caminho antigo
// (confirmar o laudo vira confirmar página a página; sem "quem sou eu", a sessão é conferida pela lista de crianças).
import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import {
  MutationCache,
  QueryCache,
  QueryClient,
  QueryClientProvider,
  useInfiniteQuery,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
  type InfiniteData,
  type UseInfiniteQueryResult,
  type UseMutationResult,
  type UseQueryResult,
} from '@tanstack/react-query'
import type { Decisao, Perfil } from '../../contrato/codigos.ts'
import type * as e from '../../contrato/esquemas.ts'
import {
  aoMudarAAba,
  aoVerNovidade,
  emAndamento,
  marcaDoAndamento,
  proximoPasso,
  relogioNovo,
  situacaoDaEspera,
  type RelogioDaEspera,
} from '../dominio/envio/acompanhar.ts'
import { idDoAparelho } from '../sessao/aparelho.ts'
import { NINGUEM, podeAlgo, type ContextoDoAdaptador } from './adaptadores/comum.ts'
import { adaptarConferencia, examesSemUnidade, unidadeGuardadaDe, type UnidadesDoCatalogo } from './adaptadores/conferencia.ts'
import { aoSair, limparAoSair } from './aoSair.ts'
import { enviadosNestaAba, marcarEnviadoNestaAba } from './enviadosNestaAba.ts'

// As contas da tela de conferir, puras, para as telas importarem daqui junto com os ganchos.
export { faltaParaConfirmarOLaudo, valorParaGuardar } from './adaptadores/conferencia.ts'
import { adaptarAvisos, adaptarObservacoes, adaptarSobre, adaptarVisaoDaEscola } from './adaptadores/escola.ts'
import { adaptarExames, adaptarSerie, adaptarSeries, comPontosDaSerie } from './adaptadores/exames.ts'
import { adaptarDocumento, adaptarLinhaDoTempo } from './adaptadores/linha.ts'
import { adaptarCriancas, adaptarEu, adaptarPessoas } from './adaptadores/quem.ts'
import { criarCliente, type Cliente } from './cliente.ts'
import { ehErroDaApi, ehRotaInexistente, type ErroDaApi } from './erros.ts'
import { criarPorta } from './http.ts'
import type {
  ArquivoBaixado,
  Aviso,
  Conferencia,
  CriancaDaLista,
  Documento,
  EntradaPeloLink,
  Eu,
  ExameDaLista,
  LinhaDoTempo,
  Observacao,
  OQueBaixar,
  Pessoa,
  PessoasDaCrianca,
  Serie,
  SobreACrianca,
  VisaoDaEscola,
} from './modelos.ts'

// ---------------------------------------------------------------------------------------------
// Chaves e provedor
// ---------------------------------------------------------------------------------------------

/**
 * Chaves das consultas. Cada recurso tem a sua raiz, para invalidar um não arrastar outro (invalidar o documento
 * não pode buscar de novo a imagem das páginas, que fica registrada a cada busca).
 */
export const chaves = {
  eu: () => ['eu'] as const,
  criancas: () => ['criancas'] as const,
  linha: (childId: string) => ['linha', childId] as const,
  todasAsLinhas: () => ['linha'] as const,
  sobre: (childId: string) => ['sobre', childId] as const,
  escola: (childId: string) => ['escola', childId] as const,
  avisos: (childId: string) => ['avisos', childId] as const,
  pessoas: (childId: string) => ['pessoas', childId] as const,
  exames: (childId: string) => ['exames', childId] as const,
  todosOsExames: () => ['exames'] as const,
  series: (childId: string) => ['serie', childId] as const,
  serie: (childId: string, exameId: string) => ['serie', childId, exameId] as const,
  /** Várias séries numa leitura só, embaixo da raiz da criança: invalidar `series(childId)` leva junto. */
  variasSeries: (childId: string, exameIds: readonly string[]) => ['serie', childId, { varias: [...exameIds].sort() }] as const,
  todasAsSeries: () => ['serie'] as const,
  documento: (documentId: string) => ['documento', documentId] as const,
  leituras: (documentId: string) => ['leituras', documentId] as const,
  pagina: (documentId: string, numero: number) => ['pagina', documentId, numero] as const,
  paginasDoDocumento: (documentId: string) => ['pagina', documentId] as const,
}

export interface OpcoesDasConsultas {
  /** Chamado quando qualquer leitura ou escrita volta 401: a moldura leva a /entrar. */
  aoPerderASessao?: () => void
}

/** Uma resposta vale por 5 minutos: menos leituras repetidas no registro de acessos da família. */
const VALIDADE = 5 * 60_000

export function novoClienteDeConsultas(opcoes: OpcoesDasConsultas = {}): QueryClient {
  // O 401 em si é tratado por quem leva a /entrar (src/main.tsx, com `encerrarNaAba` de src/moldura/fimDaSessao.ts):
  // ele apaga a memória das consultas e o que as telas registraram em `aoSair`, uma vez, junto com a troca de tela.
  // Apagar também daqui faria a limpeza em dobro, e a tela ainda montada pediria tudo de novo (outro 401).
  const aoErrar = (erro: unknown) => {
    if (ehErroDaApi(erro) && erro.tipo === 'sem_sessao') opcoes.aoPerderASessao?.()
  }
  const consultas = new QueryClient({
    queryCache: new QueryCache({ onError: aoErrar }),
    mutationCache: new MutationCache({ onError: aoErrar }),
    defaultOptions: {
      queries: {
        retry: false,
        refetchOnWindowFocus: false,
        refetchOnReconnect: false,
        staleTime: VALIDADE,
      },
      mutations: { retry: false },
    },
  })
  // A imagem de cada página vive num endereço blob: na memória da aba. Quando a consulta sai do cache (sair, 401,
  // laudo descartado), o endereço é liberado.
  consultas.getQueryCache().subscribe((evento) => {
    if (evento.type !== 'removed' || evento.query.queryKey[0] !== 'pagina') return
    const endereco: unknown = evento.query.state.data
    if (typeof endereco === 'string' && endereco.startsWith('blob:')) URL.revokeObjectURL(endereco)
  })
  return consultas
}

function clientePadrao(): Cliente {
  return criarCliente(
    criarPorta({
      // Em desenvolvimento, campo que o contrato não conhece é sinal de que o contrato ficou para trás.
      aoDesconhecer: import.meta.env.DEV
        ? (rota, sobras) => console.warn(`Resposta de ${rota} com campos fora do contrato: ${sobras.join(', ')}`)
        : undefined,
    }),
  )
}

const ContextoDoCliente = createContext<Cliente | null>(null)
let clienteGlobal: Cliente | null = null

function useCliente(): Cliente {
  const doContexto = useContext(ContextoDoCliente)
  if (doContexto) return doContexto
  clienteGlobal ??= clientePadrao()
  return clienteGlobal
}

/**
 * Envolve o aplicativo: o cliente das consultas e a porta do back. Os testes passam um `cliente` falso.
 * Exemplo (src/main.tsx): `<ProvedorDosDados opcoes={{ aoPerderASessao }}>...</ProvedorDosDados>`.
 */
export function ProvedorDosDados(props: {
  children?: ReactNode
  consultas?: QueryClient
  cliente?: Cliente
  opcoes?: OpcoesDasConsultas
}): ReactNode {
  const [consultas] = useState(() => props.consultas ?? novoClienteDeConsultas(props.opcoes))
  const [cliente] = useState(() => props.cliente ?? clientePadrao())
  return createElement(
    ContextoDoCliente.Provider,
    { value: cliente },
    createElement(QueryClientProvider, { client: consultas }, props.children),
  )
}

// ---------------------------------------------------------------------------------------------
// Quem usa, crianças e pessoas
// ---------------------------------------------------------------------------------------------

async function buscarCriancas(cliente: Cliente, sinal?: AbortSignal): Promise<e.Crianca[]> {
  const todas: e.Crianca[] = []
  let cursor: string | null = null
  do {
    const pagina: e.MinhasCriancas = await cliente.minhasCriancas(cursor, sinal)
    todas.push(...pagina.items)
    cursor = pagina.nextCursor
  } while (cursor !== null)
  return todas
}

/**
 * Quem está usando, se houver alguém: para as telas fora da Guarda ("não encontramos") mostrarem a conta no alto. Sem
 * sessão, devolve nulo e não leva para /entrar (main.tsx não desvia quem tem `semDesvio`).
 */
export function useEuSeHouver(ligado = true): Eu | null {
  const cliente = useCliente()
  const consulta = useQuery<e.Eu | null, ErroDaApi, Eu | null>({
    queryKey: [...chaves.eu(), 'se-houver'],
    queryFn: ({ signal }) => cliente.eu(signal),
    select: (bruto) => (bruto === null ? null : adaptarEu(bruto)),
    meta: { semDesvio: true },
    enabled: ligado,
  })
  return consulta.data ?? null
}

/**
 * Quem está usando. Sem sessão, dá erro `sem_sessao` (401) em todo back: no da demonstração, sem a rota /me, a sessão
 * é conferida pela lista de crianças (a mesma consulta de `useCriancas`, sem pedir duas vezes).
 */
export function useEu(): UseQueryResult<Eu, ErroDaApi> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useQuery<e.Eu | null, ErroDaApi, Eu>({
    queryKey: chaves.eu(),
    queryFn: async ({ signal }) => {
      const eu = await cliente.eu(signal)
      if (eu === null) {
        await consultas.fetchQuery({ queryKey: chaves.criancas(), queryFn: () => buscarCriancas(cliente), staleTime: VALIDADE })
      }
      return eu
    },
    select: adaptarEu,
  })
}

/** As crianças de quem usa: quem tem laudo esperando primeiro, o resto em ordem alfabética. */
export function useCriancas(): UseQueryResult<CriancaDaLista[], ErroDaApi> {
  const cliente = useCliente()
  return useQuery<e.Crianca[], ErroDaApi, CriancaDaLista[]>({
    queryKey: chaves.criancas(),
    queryFn: ({ signal }) => buscarCriancas(cliente, signal),
    select: adaptarCriancas,
  })
}

function useCriancaDaLista(childId: string | undefined): CriancaDaLista | null {
  const { data } = useCriancas()
  return childId === undefined ? null : (data?.find((c) => c.id === childId) ?? null)
}

const SEM_PESSOAS: readonly Pessoa[] = []

/** A constelação da criança: as pessoas e o estado de cada estrela. */
export function usePessoas(childId: string): UseQueryResult<PessoasDaCrianca, ErroDaApi> {
  return usePessoasOpcional(childId)
}

function usePessoasOpcional(childId: string | undefined): UseQueryResult<PessoasDaCrianca, ErroDaApi> {
  const cliente = useCliente()
  const meuGrupo = useCriancaDaLista(childId)?.meuGrupo ?? null
  const adaptar = useCallback((bruto: e.Pessoas | null) => adaptarPessoas(bruto, meuGrupo), [meuGrupo])
  return useQuery<e.Pessoas | null, ErroDaApi, PessoasDaCrianca>({
    queryKey: chaves.pessoas(childId ?? ''),
    queryFn: ({ signal }) => cliente.pessoas(childId ?? '', signal),
    select: adaptar,
    enabled: childId !== undefined,
  })
}

/** Quem olha, o perfil na criança e as pessoas dela: o que os adaptadores precisam para dizer "você" e os nomes. */
function useContexto(childId: string | undefined): ContextoDoAdaptador {
  const eu = useEu().data ?? NINGUEM
  const perfil = useCriancaDaLista(childId)?.perfil ?? null
  const pessoas = usePessoasOpcional(childId).data?.pessoas ?? SEM_PESSOAS
  return useMemo(() => ({ eu, perfil, pessoas, enviadosNestaAba }), [eu, perfil, pessoas])
}

// ---------------------------------------------------------------------------------------------
// Linha do tempo e documento
// ---------------------------------------------------------------------------------------------

export type ConsultaDaLinhaDoTempo = UseInfiniteQueryResult<LinhaDoTempo, ErroDaApi> & {
  /** Pede os registros mais antigos (o back manda 50 por vez). Cada pedido é uma leitura registrada. */
  carregarMais: () => void
  carregandoMais: boolean
}

/**
 * A linha do tempo da criança. `enabled` falso não lê: cada leitura vira uma linha no registro de acessos que a família
 * vê, e quem só precisa dela às vezes (Exames) não paga a leitura inteira à toa.
 */
export function useLinhaDoTempo(childId: string, opcoes: { enabled?: boolean } = {}): ConsultaDaLinhaDoTempo {
  const cliente = useCliente()
  const ctx = useContexto(childId)
  const adaptar = useCallback((dados: InfiniteData<e.LinhaDoTempo, string | null>) => adaptarLinhaDoTempo(dados.pages, ctx), [ctx])
  const consulta = useInfiniteQuery<e.LinhaDoTempo, ErroDaApi, LinhaDoTempo, readonly unknown[], string | null>({
    queryKey: chaves.linha(childId),
    queryFn: ({ pageParam, signal }) => cliente.linhaDoTempo(childId, pageParam, signal),
    initialPageParam: null,
    getNextPageParam: (ultima) => ultima.nextCursor,
    select: adaptar,
    enabled: opcoes.enabled ?? true,
  })
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = consulta
  const carregarMais = useCallback(() => {
    if (hasNextPage && !isFetchingNextPage) void fetchNextPage()
  }, [hasNextPage, isFetchingNextPage, fetchNextPage])
  return Object.assign(consulta, { carregarMais, carregandoMais: isFetchingNextPage })
}

function abaEstaVisivel(): boolean {
  return typeof document === 'undefined' || document.visibilityState !== 'hidden'
}

/**
 * Como anda a consulta repetida do documento:
 * - `consultando`: a leitura anda e o gancho consulta de novo sozinho, espaçando (2 a 8 s);
 * - `aba_oculta`: parou porque a aba saiu de vista; quando ela volta, consulta na hora e a espera recomeça;
 * - `espera_esgotada`: nada mudou por 6 minutos com a aba à vista; parou e a tela explica (`esperarMais` volta a
 *   acompanhar);
 * - `terminou`: a leitura saiu do andamento (ou o documento ainda não chegou).
 */
export type EsperaDoDocumento = 'consultando' | 'aba_oculta' | 'espera_esgotada' | 'terminou'

export type ConsultaDoDocumento = UseQueryResult<Documento, ErroDaApi> & {
  espera: EsperaDoDocumento
  esperarMais: () => void
}

/**
 * O documento e o andamento da leitura. `childId` é opcional: com ele, no back de hoje, o adaptador sabe o perfil
 * de quem olha e diz melhor o que ela pode fazer; no back corrigido o próprio documento diz.
 */
export function useDocumento(documentId: string, childId?: string): ConsultaDoDocumento {
  const cliente = useCliente()
  const consultas = useQueryClient()
  const ctx = useContexto(childId)
  // Só para redesenhar quando a aba some ou volta: o relógio da espera, que decide, fica no `acompanhamento`.
  const [, setAbaVisivel] = useState(abaEstaVisivel)
  const acompanhamento = useRef<{ relogio: RelogioDaEspera; marca: string }>({
    relogio: relogioNovo(Date.now(), abaEstaVisivel()),
    marca: '',
  })
  const adaptar = useCallback((bruto: e.Documento) => adaptarDocumento(bruto, ctx), [ctx])

  const consulta = useQuery<e.Documento, ErroDaApi, Documento>({
    queryKey: chaves.documento(documentId),
    queryFn: ({ signal }) => cliente.documento(documentId, signal),
    select: adaptar,
    refetchInterval: (query) => {
      const bruto = query.state.data
      if (bruto === undefined) return false
      // O documento deixou de existir (descartado em outra aba) ou a sessão caiu: consultar de novo só repetiria o
      // erro, e cada 404 vira uma linha no registro de acessos.
      const erro = query.state.error
      if (query.state.status === 'error' && ehErroDaApi(erro) && (erro.tipo === 'nao_encontrado' || erro.tipo === 'sem_sessao')) {
        return false
      }
      const { relogio } = acompanhamento.current
      const agora = Date.now()
      const passo = proximoPasso({
        status: bruto.status,
        desdeOEnvioMs: agora - relogio.desde,
        semNovidadeHaMs: agora - relogio.ultimaNovidade,
        abaVisivel: relogio.ocultaDesde === null,
      })
      return passo.tipo === 'consultar' ? passo.emMs : false
    },
    refetchIntervalInBackground: false,
  })
  const { refetch } = consulta

  // A aba some e volta: com ela oculta nada se consulta e o tempo não conta; na volta, consulta na hora, antes de a
  // tela concluir qualquer coisa.
  useEffect(() => {
    const aoMudar = () => {
      const visivel = abaEstaVisivel()
      const antes = acompanhamento.current.relogio
      acompanhamento.current.relogio = aoMudarAAba(antes, visivel, Date.now())
      setAbaVisivel(visivel)
      const guardado = consultas.getQueryData<e.Documento>(chaves.documento(documentId))
      if (visivel && antes.ocultaDesde !== null && guardado !== undefined && emAndamento(guardado.status)) void refetch()
    }
    document.addEventListener('visibilitychange', aoMudar)
    return () => document.removeEventListener('visibilitychange', aoMudar)
  }, [consultas, documentId, refetch])

  // Novidade no andamento: guarda a hora (para a espera) e busca de novo as leituras das páginas que ficaram prontas.
  const bruto = consulta.data?.doContrato
  const marca = bruto ? marcaDoAndamento(bruto) : ''
  useEffect(() => {
    if (marca === '' || marca === acompanhamento.current.marca) return
    const primeira = acompanhamento.current.marca === ''
    acompanhamento.current.marca = marca
    acompanhamento.current.relogio = aoVerNovidade(acompanhamento.current.relogio, Date.now())
    if (!primeira) void consultas.invalidateQueries({ queryKey: chaves.leituras(documentId) })
  }, [marca, documentId, consultas])

  const esperarMais = useCallback(() => {
    acompanhamento.current.relogio = relogioNovo(Date.now(), abaEstaVisivel())
    void refetch()
  }, [refetch])

  // Ler dataUpdatedAt faz a tela redesenhar a cada consulta, mesmo quando o documento não mudou.
  const espera: EsperaDoDocumento =
    bruto === undefined
      ? 'terminou'
      : situacaoDaEspera(bruto.status, acompanhamento.current.relogio, Math.max(consulta.dataUpdatedAt, Date.now()))
  return Object.assign(consulta, { espera, esperarMais })
}

/** O que fica no cache das leituras: a resposta do back e a unidade do catálogo dos exames que vieram sem ela. */
interface LeiturasEmCache {
  bruto: e.Leituras
  unidades: UnidadesDoCatalogo
}

/**
 * A unidade padrão dos exames cujo item veio sem `unidadePadrao` (back da dev: o leitor não converteu, R4-1). O back
 * exige essa unidade em "corrigido" e não tem rota de catálogo; a série do exame responde a unidade do catálogo atual,
 * mesmo sem ponto. Primeiro o que já está na memória (lista de exames, série aberta); só então uma leitura por exame
 * que falta, guardada como a série dele (o gráfico reaproveita). No back da demonstração o item já vem com a unidade.
 */
/** A unidade padrão de cada exame já descoberta nesta aba: o catálogo não muda numa sessão. Some com a conta. */
const UNIDADE_DO_EXAME = new Map<string, string>()
/** Os exames cuja série já foi pedida para cada laudo: nunca mais de uma leitura por exame por conferência. */
const SERIE_PEDIDA = new Set<string>()
aoSair(() => {
  UNIDADE_DO_EXAME.clear()
  SERIE_PEDIDA.clear()
})

/**
 * A unidade padrão dos exames cujo item veio sem `unidadePadrao` (back da dev: o leitor não converteu, R4-1). O back
 * exige essa unidade em "corrigido" e não tem rota de catálogo. Primeiro o que já está na memória (o que esta aba já
 * descobriu, a lista de exames da criança, que traz a unidade do catálogo de cada exame com valor, e a série já aberta);
 * só então a série do exame, que responde a unidade do catálogo mesmo sem ponto. Cada leitura dessas vira uma linha no
 * registro de acessos da família: uma por exame por laudo, no máximo, e só para quem pode ver as curvas (senão, 404 e
 * "negado" no registro). No back da demonstração o item já vem com a unidade e nada disto roda.
 */
async function unidadesQueFaltam(
  consultas: QueryClient,
  cliente: Cliente,
  childId: string,
  documentId: string,
  bruto: e.Leituras,
): Promise<UnidadesDoCatalogo> {
  const unidades: Record<string, string> = {}
  const lista = consultas.getQueryData<e.Exames>(chaves.exames(childId))
  const faltam: string[] = []
  for (const codigo of examesSemUnidade(bruto)) {
    const naMemoria =
      UNIDADE_DO_EXAME.get(codigo) ??
      lista?.items.find((x) => x.exameId === codigo)?.unidade ??
      consultas.getQueryData<e.Serie>(chaves.serie(childId, codigo))?.unidade ??
      null
    if (naMemoria !== null) unidades[codigo] = naMemoria
    else if (!SERIE_PEDIDA.has(`${documentId}:${codigo}`)) faltam.push(codigo)
  }
  if (faltam.length === 0) return unidades
  // O perfil sai da lista de crianças (já na memória quando a tela abre; senão, a mesma busca de `useCriancas`).
  const criancas = await consultas.fetchQuery({ queryKey: chaves.criancas(), queryFn: () => buscarCriancas(cliente), staleTime: VALIDADE })
  const perfil: Perfil | null = criancas.find((c) => c.childId === childId)?.perfil ?? null
  if (!podeAlgo(perfil, 'CurvasDeExame')) return unidades
  for (const codigo of faltam) {
    SERIE_PEDIDA.add(`${documentId}:${codigo}`)
    try {
      const serie = await consultas.fetchQuery({
        queryKey: chaves.serie(childId, codigo),
        queryFn: ({ signal }) => cliente.serie(childId, codigo, signal),
        staleTime: VALIDADE,
      })
      if (serie.unidade !== null) {
        UNIDADE_DO_EXAME.set(codigo, serie.unidade)
        unidades[codigo] = serie.unidade
      }
    } catch (erro) {
      // Sem a unidade, a tela diz que não sabe em que unidade guardar; só a sessão perdida interrompe.
      if (ehErroDaApi(erro) && erro.tipo === 'sem_sessao') throw erro
    }
  }
  return unidades
}

/**
 * As leituras do laudo, para conferir. O gancho do documento busca de novo quando uma página fica pronta.
 * `childId` é opcional: com ele, o adaptador sabe dizer quem guardou cada decisão ("você", o nome da médica), e o
 * item que veio sem a unidade guardada ganha a do catálogo (ver `unidadesQueFaltam`).
 */
export function useLeituras(documentId: string, childId?: string): UseQueryResult<Conferencia, ErroDaApi> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  const ctx = useContexto(childId)
  const adaptar = useCallback(
    (dados: LeiturasEmCache) => adaptarConferencia(documentId, dados.bruto, ctx, dados.unidades),
    [documentId, ctx],
  )
  return useQuery<LeiturasEmCache, ErroDaApi, Conferencia>({
    queryKey: chaves.leituras(documentId),
    queryFn: async ({ signal }) => {
      const bruto = await cliente.leituras(documentId, signal)
      const unidades = childId === undefined ? {} : await unidadesQueFaltam(consultas, cliente, childId, documentId, bruto)
      return { bruto, unidades }
    },
    select: adaptar,
  })
}

/**
 * A imagem de uma página, como endereço local (blob:) para o visor. Buscada uma vez: cada busca é registrada no
 * registro de acessos e chama o leitor. `ligado` falso não busca (por exemplo, enquanto a página ainda lê).
 */
export function useImagemDaPagina(documentId: string, numero: number, ligado = true): UseQueryResult<string, ErroDaApi> {
  const cliente = useCliente()
  return useQuery<string, ErroDaApi>({
    queryKey: chaves.pagina(documentId, numero),
    queryFn: async ({ signal }) => URL.createObjectURL(await cliente.paginaDoDocumento(documentId, numero, signal)),
    enabled: ligado,
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: Number.POSITIVE_INFINITY,
  })
}

// ---------------------------------------------------------------------------------------------
// Exames
// ---------------------------------------------------------------------------------------------

/** Os exames da criança, em ordem alfabética, com os pontos do gráfico pequeno quando o back manda. */
export function useExames(childId: string): UseQueryResult<ExameDaLista[], ErroDaApi> {
  const cliente = useCliente()
  return useQuery<e.Exames, ErroDaApi, ExameDaLista[]>({
    queryKey: chaves.exames(childId),
    queryFn: ({ signal }) => cliente.exames(childId, signal),
    select: adaptarExames,
  })
}

export function useSerie(childId: string, exameId: string): UseQueryResult<Serie, ErroDaApi> {
  const cliente = useCliente()
  const ctx = useContexto(childId)
  const adaptar = useCallback((bruto: e.Serie) => adaptarSerie(bruto, ctx), [ctx])
  return useQuery<e.Serie, ErroDaApi, Serie>({
    queryKey: chaves.serie(childId, exameId),
    queryFn: ({ signal }) => cliente.serie(childId, exameId, signal),
    select: adaptar,
  })
}

/**
 * Várias curvas numa leitura só (GET /children/{id}/exams/series, desde d4f1cdb), uma linha só no registro de acessos;
 * sem `exameIds`, todas. Só vêm os exames com ponto. No back sem a rota (o da demonstração), `data` vem nulo: a tela
 * pede a série de cada exame quando abrir o gráfico dele.
 */
export function useSeries(childId: string, exameIds?: readonly string[]): UseQueryResult<Serie[] | null, ErroDaApi> {
  const cliente = useCliente()
  const ctx = useContexto(childId)
  const adaptar = useCallback((bruto: e.Series | null) => (bruto === null ? null : adaptarSeries(bruto, ctx)), [ctx])
  return useQuery<e.Series | null, ErroDaApi, Serie[] | null>({
    queryKey: chaves.variasSeries(childId, exameIds ?? []),
    queryFn: ({ signal }) => cliente.series(childId, exameIds, signal),
    select: adaptar,
  })
}

/** O que a lista de exames tem na mão: os exames, já com os pontos quando deu para ter, e o andamento da busca. */
export interface ExamesComPontos {
  /** A leitura da lista (GET /exams): pendente, erro e tentar de novo saem daqui. */
  exames: UseQueryResult<ExameDaLista[], ErroDaApi>
  /** A lista com os pontos de cada exame. Enquanto as séries chegam (ou se alguma faltou), exame sem série fica com `pontos` nulo. */
  lista: ExameDaLista[] | undefined
  /** Ainda falta chegar a série de algum exame. */
  buscando: boolean
  /** A série de algum exame não veio: a tela mostra a tabela, com o gráfico a um clique. */
  faltou: boolean
}

interface SeriesDaLista {
  dados: (e.Serie | undefined)[]
  buscando: boolean
  faltou: boolean
}

function juntarSeries(resultados: UseQueryResult<e.Serie>[]): SeriesDaLista {
  return {
    dados: resultados.map((r) => r.data),
    buscando: resultados.some((r) => r.isPending),
    faltou: resultados.some((r) => r.isError),
  }
}

/**
 * Os exames com os pontos do gráfico pequeno, em qualquer back. O da dev manda os pontos em /exams, numa leitura só.
 * O da demonstração não manda: aí a lista pede a série de cada exame (uma leitura por exame, cada uma com a sua linha
 * no registro de acessos) e guarda na mesma memória que o gráfico grande usa, que depois abre sem pedir de novo.
 */
export function useExamesComPontos(childId: string): ExamesComPontos {
  const cliente = useCliente()
  const exames = useExames(childId)
  const semPontos = useMemo(() => (exames.data ?? []).filter((x) => x.pontos === null).map((x) => x.id), [exames.data])
  const series = useQueries({
    queries: semPontos.map((exameId) => ({
      queryKey: chaves.serie(childId, exameId),
      queryFn: ({ signal }: { signal: AbortSignal }) => cliente.serie(childId, exameId, signal),
    })),
    combine: juntarSeries,
  })
  const lista = useMemo(() => {
    if (!exames.data) return undefined
    const porExame = new Map(semPontos.map((id, i) => [id, series.dados[i]]))
    return exames.data.map((x) => {
      const serie = porExame.get(x.id)
      return x.pontos === null && serie ? comPontosDaSerie(x, serie) : x
    })
  }, [exames.data, semPontos, series.dados])
  return { exames, lista, buscando: series.buscando, faltou: series.faltou }
}

// ---------------------------------------------------------------------------------------------
// Sobre, escola, avisos e observações
// ---------------------------------------------------------------------------------------------

export function useSobre(childId: string): UseQueryResult<SobreACrianca, ErroDaApi> {
  const cliente = useCliente()
  return useQuery<e.SobreACrianca, ErroDaApi, SobreACrianca>({
    queryKey: chaves.sobre(childId),
    queryFn: ({ signal }) => cliente.sobre(childId, signal),
    select: adaptarSobre,
  })
}

function useEscolaBruta<T>(
  childId: string,
  adaptar: (bruto: e.VisaoDaEscola) => T,
  enabled = true,
): UseQueryResult<T, ErroDaApi> {
  const cliente = useCliente()
  return useQuery<e.VisaoDaEscola, ErroDaApi, T>({
    queryKey: chaves.escola(childId),
    queryFn: ({ signal }) => cliente.visaoDaEscola(childId, signal),
    select: adaptar,
    enabled,
  })
}

/**
 * A tela da escola: cartão, avisos e observações, numa leitura só. `enabled` falso não lê (a moldura espera a guarda
 * decidir quem é a conta: a família que cai na rota da escola não dispara a leitura antes de ser levada à casa).
 */
export function useVisaoDaEscola(childId: string, opcoes: { enabled?: boolean } = {}): UseQueryResult<VisaoDaEscola, ErroDaApi> {
  const ctx = useContexto(childId)
  const adaptar = useCallback((bruto: e.VisaoDaEscola) => adaptarVisaoDaEscola(bruto, ctx), [ctx])
  return useEscolaBruta(childId, adaptar, opcoes.enabled ?? true)
}

/** As observações da escola, pela mesma rota da escola (a família lê ali as de todas as contas de escola). */
export function useObservacoes(childId: string): UseQueryResult<Observacao[], ErroDaApi> {
  const ctx = useContexto(childId)
  const adaptar = useCallback((bruto: e.VisaoDaEscola) => adaptarObservacoes(bruto, ctx), [ctx])
  return useEscolaBruta(childId, adaptar)
}

export function useAvisos(childId: string): UseQueryResult<Aviso[], ErroDaApi> {
  const cliente = useCliente()
  const ctx = useContexto(childId)
  const adaptar = useCallback((bruto: e.Alertas) => adaptarAvisos(bruto, ctx), [ctx])
  return useQuery<e.Alertas, ErroDaApi, Aviso[]>({
    queryKey: chaves.avisos(childId),
    queryFn: ({ signal }) => cliente.alertas(childId, signal),
    select: adaptar,
  })
}

// ---------------------------------------------------------------------------------------------
// Escritas
// ---------------------------------------------------------------------------------------------

export function usePedirLink(): UseMutationResult<void, ErroDaApi, { email: string; celular: string }> {
  const cliente = useCliente()
  return useMutation({ mutationFn: (dados) => cliente.pedirLink(dados) })
}

/**
 * Entrou uma conta: nada da anterior sobra para ela neste navegador, nem o que as telas guardam fora do cache
 * (`aoSair`) nem a memória das consultas (as imagens das páginas são liberadas ao sair dela). É a única limpeza da
 * entrada; a tela de entrar só avisa as outras abas.
 */
function aoEntrar(consultas: QueryClient): void {
  limparAoSair()
  consultas.removeQueries()
}

/** O clique em "Entrar" do link. Aparelho novo: o código vai por SMS e a entrada fecha em `useConfirmarCodigo`. */
export function useEntrarPeloLink(): UseMutationResult<EntradaPeloLink, ErroDaApi, { token: string }> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: ({ token }) => cliente.confirmarLink({ token, deviceId: idDoAparelho() }),
    onSuccess: (entrada) => {
      if (entrada.entrou) aoEntrar(consultas)
    },
  })
}

/** O código do SMS em navegador novo (o do link aberto). */
export function useConfirmarCodigo(): UseMutationResult<void, ErroDaApi, { token: string; codigo: string }> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: ({ token, codigo }) => cliente.confirmarAparelho({ token, codigo, deviceId: idDoAparelho() }),
    onSuccess: () => aoEntrar(consultas),
  })
}

/**
 * Pede ao back o fim da sessão neste navegador. Só o pedido: apagar desta aba o que era da conta (a memória das
 * consultas e o que as telas registraram em `aoSair`) é de `encerrarNaAba` (src/moldura/fimDaSessao.ts), que a tela
 * de sair chama no sucesso, a saída por falta de uso chama antes do pedido e src/main.tsx chama no 401. Assim a
 * limpeza acontece uma vez, e nada some quando a rede falha ao sair (a tela diz que não saiu).
 */
export function useSair(): UseMutationResult<void, ErroDaApi, void> {
  const cliente = useCliente()
  return useMutation({ mutationFn: () => cliente.sair() })
}

export function useCriarHistorico(): UseMutationResult<{ childId: string }, ErroDaApi, e.CriarHistorico> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: async (dados) => ({ childId: (await cliente.criarHistorico(dados)).childId }),
    onSuccess: () => consultas.invalidateQueries({ queryKey: chaves.criancas() }),
  })
}

/** Envia o laudo como está (PDF cru). Erros do leitor: `motor_ocupado`, `motor_indisponivel`, `motor_falhou`. */
export function useEnviarDocumento(): UseMutationResult<
  { documentId: string },
  ErroDaApi,
  { childId: string; arquivo: Blob; sinal?: AbortSignal }
> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: async ({ childId, arquivo, sinal }) => ({
      documentId: (await cliente.enviarDocumento(childId, arquivo, sinal)).documentId,
    }),
    onSuccess: ({ documentId }, { childId }) => {
      // Prova de "enviado por você" no back que não diz (o da demonstração): ver src/api/enviadosNestaAba.ts.
      marcarEnviadoNestaAba(documentId)
      return Promise.all([
        consultas.invalidateQueries({ queryKey: chaves.linha(childId) }),
        consultas.invalidateQueries({ queryKey: chaves.criancas() }),
      ])
    },
  })
}

export interface PedidoDeDecisao {
  documentId: string
  /** O id do item (readingId). */
  itemId: string
  decisao: Decisao
  /** Em "corrigido": o valor na unidade guardada (`valorParaGuardar` converte o número do papel). */
  valorCorrigido?: number | null
  /**
   * Em "corrigido": a unidade em que `valorCorrigido` está, a `unidadeGuardada` do item. O back da dev (d4f1cdb) exige,
   * igual à unidade padrão do exame (senão, 400 `decisao_invalida`); o da demonstração ignora. Sem o campo, vale a
   * unidade guardada do item na conferência em memória; nula, não vai.
   */
  unidadeCorrigida?: string | null
}

/** A unidade guardada do item na conferência em memória (a do back, ou a do catálogo para o item que veio sem ela). */
function unidadeNaMemoria(consultas: QueryClient, documentId: string, itemId: string): string | null {
  const guardado = consultas.getQueryData<LeiturasEmCache>(chaves.leituras(documentId))
  const item = guardado?.bruto.paginas.flatMap((p) => p.itens).find((i) => i.readingId === itemId)
  return item ? unidadeGuardadaDe(item, guardado?.unidades) : null
}

/**
 * Guarda a decisão de um item na hora. A tela já mostra a decisão antes da resposta; se o pedido falhar, volta ao
 * que era e busca de novo. Com sucesso, as leituras não são lidas de novo (cada leitura vira uma linha no registro
 * da família): o que a tela mostra é o que o back aceitou. Repetir é seguro: o back grava por cima, sem duplicar.
 */
export function useDecidir(): UseMutationResult<void, ErroDaApi, PedidoDeDecisao, { antes: LeiturasEmCache | undefined }> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: ({ documentId, itemId, decisao, valorCorrigido, unidadeCorrigida }) => {
      if (decisao !== 'corrigido') return cliente.decidir(itemId, { decisao })
      const unidade = unidadeCorrigida === undefined ? unidadeNaMemoria(consultas, documentId, itemId) : unidadeCorrigida
      return cliente.decidir(itemId, {
        decisao,
        valorCorrigido: valorCorrigido ?? null,
        ...(unidade === null ? {} : { unidadeCorrigida: unidade }),
      })
    },
    onMutate: async ({ documentId, itemId, decisao, valorCorrigido }) => {
      const chave = chaves.leituras(documentId)
      await consultas.cancelQueries({ queryKey: chave })
      const antes = consultas.getQueryData<LeiturasEmCache>(chave)
      // Quem decide é quem usa: no back que manda `decididaPor` (LACUNA), o item passa a dizer "você".
      const eu = consultas.getQueryData<e.Eu | null>(chaves.eu())?.userId
      if (antes) {
        consultas.setQueryData<LeiturasEmCache>(chave, {
          ...antes,
          bruto: {
            ...antes.bruto,
            paginas: antes.bruto.paginas.map((p) => ({
              ...p,
              itens: p.itens.map((i) => {
                if (i.readingId !== itemId) return i
                const decidida = { ...i, decisao, valorCorrigido: decisao === 'corrigido' ? (valorCorrigido ?? null) : null }
                return 'decididaPor' in i && eu !== undefined ? { ...decidida, decididaPor: eu } : decidida
              }),
            })),
          },
        })
      }
      return { antes }
    },
    // Volta só o item que falhou, ao valor dele de antes: a fotografia inteira traria de volta o valor otimista de outra
    // decisão que também está a caminho (ou que também falhou). Depois de qualquer falha a memória pode ter se afastado
    // do back: as leituras ficam velhas e são lidas de novo.
    onError: (_, { documentId, itemId }, contexto) => {
      const antes = contexto?.antes?.bruto.paginas.flatMap((p) => p.itens).find((i) => i.readingId === itemId)
      if (antes) {
        consultas.setQueryData<LeiturasEmCache>(chaves.leituras(documentId), (agora) =>
          agora === undefined
            ? agora
            : {
                ...agora,
                bruto: {
                  ...agora.bruto,
                  paginas: agora.bruto.paginas.map((p) => ({ ...p, itens: p.itens.map((i) => (i.readingId === itemId ? antes : i)) })),
                },
              },
        )
      }
      void consultas.invalidateQueries({ queryKey: chaves.leituras(documentId) })
    },
    // A linha do tempo conta os valores a conferir; Exames e as curvas mudam quando a médica muda um valor do laudo
    // que a família já conferiu. Só o que está na tela é buscado de novo; o resto fica marcado como velho.
    onSettled: () =>
      Promise.all([
        consultas.invalidateQueries({ queryKey: chaves.todasAsLinhas() }),
        consultas.invalidateQueries({ queryKey: chaves.todosOsExames() }),
        consultas.invalidateQueries({ queryKey: chaves.todasAsSeries() }),
      ]),
  })
}

function invalidarDepoisDoLaudo(consultas: QueryClient, childId: string, documentId: string): Promise<unknown> {
  return Promise.all([
    consultas.invalidateQueries({ queryKey: chaves.documento(documentId) }),
    consultas.invalidateQueries({ queryKey: chaves.leituras(documentId) }),
    consultas.invalidateQueries({ queryKey: chaves.linha(childId) }),
    consultas.invalidateQueries({ queryKey: chaves.exames(childId) }),
    consultas.invalidateQueries({ queryKey: chaves.series(childId) }),
    consultas.invalidateQueries({ queryKey: chaves.criancas() }),
  ])
}

/**
 * "Confirmar laudo": uma confirmação para o laudo inteiro, com a data da coleta quando a conferência pede.
 * Nos dois backs vivos a rota não existe (LACUNA): confirma cada página lida e ainda não confirmada, no mesmo clique.
 */
export function useConfirmarLaudo(): UseMutationResult<
  { resultados: number },
  ErroDaApi,
  { childId: string; documentId: string; dataColeta?: string | null }
> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: async ({ documentId, dataColeta }) => {
      const corpo = dataColeta ? { dataColeta } : {}
      try {
        return await cliente.confirmarLaudo(documentId, corpo)
      } catch (erro) {
        if (!ehRotaInexistente(erro)) throw erro
      }
      const leituras = await cliente.leituras(documentId)
      let resultados = 0
      for (const pagina of leituras.paginas) {
        if (pagina.estado !== 'pronta' || pagina.confirmada) continue
        resultados += (await cliente.confirmarPagina(documentId, pagina.numero, corpo)).resultados
      }
      return { resultados }
    },
    onSettled: (_, __, { childId, documentId }) => invalidarDepoisDoLaudo(consultas, childId, documentId),
  })
}

/**
 * Tira o laudo ainda não confirmado (back da dev: a família, qualquer um; os outros, o que enviaram). Página já
 * confirmada ou estado final: 409 `pagina_ja_confirmada`. No back da demonstração a rota não existe (404 sem código)
 * e `podeDescartar` nunca vem, então a tela não oferece. Depois, o documento deixa de existir para o back: some da
 * memória, com as imagens das páginas.
 */
export function useDescartarLaudo(): UseMutationResult<void, ErroDaApi, { childId: string; documentId: string }> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: ({ documentId }) => cliente.descartarLaudo(documentId),
    onSuccess: (_, { childId, documentId }) => {
      consultas.removeQueries({ queryKey: chaves.documento(documentId) })
      consultas.removeQueries({ queryKey: chaves.leituras(documentId) })
      consultas.removeQueries({ queryKey: chaves.paginasDoDocumento(documentId) })
      return Promise.all([
        consultas.invalidateQueries({ queryKey: chaves.linha(childId) }),
        consultas.invalidateQueries({ queryKey: chaves.criancas() }),
      ])
    },
  })
}

/** "Conferir também": o médico (nível tudo) fecha a conferência dele num laudo que a família enviou. */
export function useConferirTambem(): UseMutationResult<void, ErroDaApi, { childId: string; documentId: string }> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: ({ documentId }) => cliente.conferirTambem(documentId),
    onSettled: (_, __, { childId, documentId }) => invalidarDepoisDoLaudo(consultas, childId, documentId),
  })
}

/** Registro à mão de documento sem leitura automática: tipo (até 100 letras) e data (até hoje). Uma vez só. */
export function useRegistrarManual(): UseMutationResult<
  void,
  ErroDaApi,
  { childId: string; documentId: string; data: string; tipo: string }
> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: async ({ documentId, data, tipo }) => {
      await cliente.registrarManual(documentId, { data, tipo })
    },
    onSuccess: (_, { childId, documentId }) =>
      Promise.all([
        consultas.invalidateQueries({ queryKey: chaves.documento(documentId) }),
        consultas.invalidateQueries({ queryKey: chaves.linha(childId) }),
      ]),
  })
}

/** Grava uma versão nova do cartão "Sobre a criança" (só o responsável). */
export function useGravarSobre(): UseMutationResult<void, ErroDaApi, { childId: string; conteudo: string }> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: async ({ childId, conteudo }) => {
      await cliente.gravarSobre(childId, { conteudo })
    },
    onSuccess: (_, { childId }) =>
      Promise.all([
        consultas.invalidateQueries({ queryKey: chaves.sobre(childId) }),
        consultas.invalidateQueries({ queryKey: chaves.escola(childId) }),
      ]),
  })
}

export function useMarcarCiente(): UseMutationResult<void, ErroDaApi, { childId: string; alertId: string }> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: ({ alertId }) => cliente.ciente(alertId),
    onSuccess: (_, { childId }) =>
      Promise.all([
        consultas.invalidateQueries({ queryKey: chaves.avisos(childId) }),
        consultas.invalidateQueries({ queryKey: chaves.escola(childId) }),
      ]),
  })
}

export function useEscreverObservacao(): UseMutationResult<
  { observacaoId: string },
  ErroDaApi,
  { childId: string; tema: string; texto: string }
> {
  const cliente = useCliente()
  const consultas = useQueryClient()
  return useMutation({
    mutationFn: async ({ childId, tema, texto }) => ({
      observacaoId: (await cliente.escreverObservacao(childId, { tema, texto })).observacaoId,
    }),
    onSuccess: (_, { childId }) => consultas.invalidateQueries({ queryKey: chaves.escola(childId) }),
  })
}

/** Pede o código do dia (vai por SMS). Sem ele o back não entrega download. */
export function usePedirCodigoDoDia(): UseMutationResult<void, ErroDaApi, void> {
  const cliente = useCliente()
  return useMutation({ mutationFn: () => cliente.pedirCodigoDoDia() })
}

function nomeDoArquivo(oQue: OQueBaixar): string {
  return oQue.tipo === 'laudo' ? `laudo-${oQue.documentId.slice(0, 8)}.pdf` : 'linha-do-tempo.pdf'
}

/**
 * Baixa a cópia limpa de um laudo ou a linha do tempo em PDF. Com `codigo`, confirma antes o código do dia.
 * Sem o código do dia confirmado hoje, o erro vem com o código `codigo_do_dia` (403): a tela pede o SMS
 * (`usePedirCodigoDoDia`) e chama de novo com o código. `codigo_invalido` (400): código errado ou vencido;
 * `downloads_travados` (423): um contato da conta mudou nas últimas 24 horas.
 */
export function useBaixar(): UseMutationResult<ArquivoBaixado, ErroDaApi, { oQue: OQueBaixar; codigo?: string }> {
  const cliente = useCliente()
  return useMutation({
    mutationFn: async ({ oQue, codigo }) => {
      if (codigo !== undefined) await cliente.confirmarCodigoDoDia(codigo)
      const arquivo =
        oQue.tipo === 'laudo' ? await cliente.baixarCopiaLimpa(oQue.documentId) : await cliente.baixarLinhaDoTempo(oQue.childId)
      return { arquivo, nome: nomeDoArquivo(oQue) }
    },
  })
}

/** Entrega ao navegador o arquivo baixado, para a pessoa salvar. */
export function salvarNoAparelho({ arquivo, nome }: ArquivoBaixado): void {
  const endereco = URL.createObjectURL(arquivo)
  const link = document.createElement('a')
  link.href = endereco
  link.download = nome
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(endereco), 60_000)
}
