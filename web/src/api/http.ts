// A única porta por onde o front fala com o back. Nenhuma tela chama `fetch` direto.
// Cada pedido é feito pelo nome da rota em `ROTAS` (contrato/rotas.ts): o caminho, os status de sucesso e o
// esquema de cada resposta saem de lá, e os tipos também. Toda resposta JSON passa pelo esquema antes de
// chegar à tela.
//
// O que o back exige e esta porta garante:
// - mesma origem (sem CORS): caminho relativo e cookie de sessão HttpOnly, que o navegador manda sozinho;
// - 404 igual para "não existe" e "sem permissão";
// - erro do back com código no `type`; erro do framework (401, 429, 400 de corpo quebrado) sem código:
//   a classificação é pelo status.
import * as v from 'valibot'
import { chavesDesconhecidas } from '../../contrato/estrito.ts'
import { ROTAS, montar, type Corpo, type NomeDaRota } from '../../contrato/rotas.ts'
import { ErroDaApi, codigoDoProblema, tipoPeloStatus } from './erros.ts'

type RotaDe<N extends NomeDaRota> = (typeof ROTAS)[N]
type RespostasDe<N extends NomeDaRota> = RotaDe<N>['respostas']

type CorpoDe<C> = C extends v.GenericSchema ? v.InferOutput<C> : C extends 'png' | 'pdf' ? Blob : null

/** O que volta de um pedido: o status de sucesso e o corpo já validado, um par por status previsto na rota. */
export type RespostaDe<N extends NomeDaRota> = {
  [S in keyof RespostasDe<N>]: { status: S; corpo: CorpoDe<RespostasDe<N>[S]> }
}[keyof RespostasDe<N>]

type NomesDosParametros<C extends string> = C extends `${string}{${infer P}}${infer Resto}`
  ? P | NomesDosParametros<Resto>
  : never

/** Os {parametros} do caminho da rota, tirados do próprio texto do caminho. */
export type ParametrosDe<N extends NomeDaRota> = Record<NomesDosParametros<RotaDe<N>['caminho']>, string | number>

/** Corpo de um pedido: objeto vira JSON; FormData e Blob vão como estão (o navegador põe o Content-Length). */
export type CorpoDoPedido = FormData | Blob | Readonly<Record<string, unknown>>

export interface Pedido<N extends NomeDaRota> {
  parametros: ParametrosDe<N>
  corpo?: CorpoDoPedido
  /** Parâmetros de consulta. Valor nulo ou indefinido fica de fora. */
  consulta?: Readonly<Record<string, string | number | null | undefined>>
  sinal?: AbortSignal
}

/** Rota sem {parametros} dispensa o campo `parametros`. */
export type PedidoDe<N extends NomeDaRota> = [NomesDosParametros<RotaDe<N>['caminho']>] extends [never]
  ? Omit<Pedido<N>, 'parametros'> & { parametros?: undefined }
  : Pedido<N>

export interface OpcoesDaPorta {
  /** Trocado nos testes. Padrão: o `fetch` do ambiente. */
  buscar?: typeof fetch
  /** Chamado quando a resposta traz campo que o contrato não conhece. Padrão: nada. */
  aoDesconhecer?: (rota: NomeDaRota, chaves: readonly string[]) => void
}

export interface Porta {
  pedir<N extends NomeDaRota>(rota: N, ...pedido: PedidoOpcional<N>): Promise<RespostaDe<N>>
}

type PedidoOpcional<N extends NomeDaRota> = [NomesDosParametros<RotaDe<N>['caminho']>] extends [never]
  ? [pedido?: PedidoDe<N>]
  : [pedido: PedidoDe<N>]

export function criarPorta(opcoes: OpcoesDaPorta = {}): Porta {
  const buscar = opcoes.buscar ?? ((entrada, inicio) => fetch(entrada, inicio))

  async function pedir<N extends NomeDaRota>(nome: N, ...resto: PedidoOpcional<N>): Promise<RespostaDe<N>> {
    const pedido: Partial<Pedido<N>> = resto[0] ?? {}
    const rota = ROTAS[nome]
    const url = montar(rota.caminho, pedido.parametros ?? {}) + textoDaConsulta(pedido.consulta)

    const cabecalhos: Record<string, string> = { Accept: 'application/json, application/problem+json' }
    let corpo: BodyInit | undefined
    if (pedido.corpo instanceof FormData) {
      corpo = pedido.corpo
    } else if (pedido.corpo instanceof Blob) {
      corpo = pedido.corpo
      cabecalhos['Content-Type'] = pedido.corpo.type || 'application/octet-stream'
    } else if (pedido.corpo !== undefined) {
      corpo = JSON.stringify(pedido.corpo)
      cabecalhos['Content-Type'] = 'application/json'
    }

    let resposta: Response
    try {
      resposta = await buscar(url, {
        method: rota.metodo,
        headers: cabecalhos,
        body: corpo,
        credentials: 'same-origin',
        cache: 'no-store',
        redirect: 'error',
        signal: pedido.sinal,
      })
    } catch (causa) {
      if (pedido.sinal?.aborted) throw new ErroDaApi('cancelado', 0, null, nome)
      throw new ErroDaApi('rede', 0, null, nome, causa instanceof Error ? causa.name : undefined)
    }

    const respostas: Readonly<Record<number, Corpo>> = rota.respostas
    if (!Object.hasOwn(respostas, resposta.status)) {
      throw await erroDaResposta(resposta, nome)
    }

    const esperado = respostas[resposta.status] ?? null
    if (esperado === null) {
      return { status: resposta.status, corpo: null } as RespostaDe<N>
    }
    if (esperado === 'png' || esperado === 'pdf') {
      const arquivo = await lerOuFalhar(() => resposta.blob(), resposta.status, nome)
      return { status: resposta.status, corpo: arquivo } as RespostaDe<N>
    }

    const bruto = await lerOuFalhar(() => resposta.json() as Promise<unknown>, resposta.status, nome)
    const validado = v.safeParse(esperado, bruto)
    if (!validado.success) {
      const onde = validado.issues
        .slice(0, 3)
        .map((problema) => v.getDotPath(problema) ?? '(raiz)')
        .join(', ')
      throw new ErroDaApi('contrato', resposta.status, null, nome, `campos fora do combinado: ${onde}`)
    }
    if (opcoes.aoDesconhecer) {
      const sobras = chavesDesconhecidas(bruto, validado.output)
      if (sobras.length > 0) opcoes.aoDesconhecer(nome, sobras)
    }
    return { status: resposta.status, corpo: validado.output } as RespostaDe<N>
  }

  return { pedir }
}

async function lerOuFalhar<T>(ler: () => Promise<T>, status: number, rota: string): Promise<T> {
  try {
    return await ler()
  } catch {
    throw new ErroDaApi('contrato', status, null, rota, 'corpo ilegível')
  }
}

/** Transforma uma resposta de erro em ErroDaApi. O corpo pode não ser JSON (proxy, 502 do servidor web). */
async function erroDaResposta(resposta: Response, rota: string): Promise<ErroDaApi> {
  let codigo = null
  try {
    const corpo: unknown = await resposta.json()
    if (typeof corpo === 'object' && corpo !== null && 'type' in corpo) codigo = codigoDoProblema(corpo.type)
  } catch {
    // Sem corpo ou corpo que não é JSON: vale só o status.
  }
  // Status de sucesso que a rota não previa (por exemplo 200 onde se esperava 204): o contrato ficou para trás.
  if (resposta.status >= 200 && resposta.status < 400) {
    return new ErroDaApi('contrato', resposta.status, null, rota, 'status de sucesso não previsto')
  }
  return new ErroDaApi(tipoPeloStatus(resposta.status), resposta.status, codigo, rota)
}

function textoDaConsulta(consulta: Pedido<NomeDaRota>['consulta']): string {
  if (!consulta) return ''
  const pares = new URLSearchParams()
  for (const [chave, valor] of Object.entries(consulta)) {
    if (valor !== null && valor !== undefined) pares.set(chave, String(valor))
  }
  const texto = pares.toString()
  return texto === '' ? '' : `?${texto}`
}
