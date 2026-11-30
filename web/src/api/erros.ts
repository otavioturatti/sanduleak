// Erro de uma chamada ao back, já classificado para a tela decidir o que mostrar.
// O back devolve código (no campo `type`); o texto que a pessoa lê mora em src/textos.
import { ERROS, PREFIXO_DE_ERRO, type CodigoDeErro } from '../../contrato/codigos.ts'

/**
 * De onde veio a falha:
 * - `sem_sessao`: 401. A pessoa precisa entrar de novo.
 * - `nao_encontrado`: 404. Vale para "não existe" e para "sem permissão": a tela nunca diz "sem permissão".
 * - `limite`: 429. Pedidos demais em pouco tempo.
 * - `recusado`: o back entendeu e recusou, com código próprio (400, 403, 409, 411, 413, 423).
 * - `leitor`: o leitor de laudos está fora, ocupado ou falhou (502, 503).
 * - `servidor`: 500 ou outro status inesperado.
 * - `rede`: o pedido não chegou ou a resposta não voltou.
 * - `cancelado`: a própria tela desistiu do pedido.
 * - `contrato`: a resposta chegou com forma diferente da combinada. É defeito, não situação de uso.
 */
export type TipoDeErro =
  | 'sem_sessao'
  | 'nao_encontrado'
  | 'limite'
  | 'recusado'
  | 'leitor'
  | 'servidor'
  | 'rede'
  | 'cancelado'
  | 'contrato'

export class ErroDaApi extends Error {
  readonly tipo: TipoDeErro
  /** Status HTTP, ou 0 quando não houve resposta. */
  readonly status: number
  /** Código do próprio back, quando veio. Erro do framework (401, 429) não traz. */
  readonly codigo: CodigoDeErro | null
  /** Nome da rota em `ROTAS`, para o registro de desenvolvimento. Nunca vai para a tela. */
  readonly rota: string

  constructor(tipo: TipoDeErro, status: number, codigo: CodigoDeErro | null, rota: string, detalhe?: string) {
    super(`${rota}: ${tipo}${codigo ? ` (${codigo})` : ''}${detalhe ? `: ${detalhe}` : ''}`)
    this.name = 'ErroDaApi'
    this.tipo = tipo
    this.status = status
    this.codigo = codigo
    this.rota = rota
  }
}

export function ehErroDaApi(erro: unknown): erro is ErroDaApi {
  return erro instanceof ErroDaApi
}

/** Tira o código do campo `type` de um problem+json do back. Qualquer outro `type` devolve null. */
export function codigoDoProblema(type: unknown): CodigoDeErro | null {
  if (typeof type !== 'string' || !type.startsWith(PREFIXO_DE_ERRO)) return null
  const codigo = type.slice(PREFIXO_DE_ERRO.length)
  return Object.hasOwn(ERROS, codigo) ? (codigo as CodigoDeErro) : null
}

/** Classifica pelo status. O código só refina: o 401 e o 429 vêm do framework, sem código. */
export function tipoPeloStatus(status: number): TipoDeErro {
  if (status === 401) return 'sem_sessao'
  if (status === 404) return 'nao_encontrado'
  if (status === 429) return 'limite'
  if (status === 502 || status === 503) return 'leitor'
  if (status >= 400 && status < 500) return 'recusado'
  return 'servidor'
}

/**
 * A rota não existe neste back (404 do roteamento, sem código próprio). Serve para cair no comportamento do back de
 * hoje quando uma rota LACUNA ainda não chegou. O 404 do próprio back ("não encontrado" ou sem permissão) traz o
 * código `nao_encontrado` e não entra aqui.
 */
export function ehRotaInexistente(erro: unknown): boolean {
  return ehErroDaApi(erro) && erro.status === 404 && erro.codigo === null
}
