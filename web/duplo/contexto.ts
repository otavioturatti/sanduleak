// O que cada rota recebe do núcleo: o estado, o pedido já lido, quem está na sessão e a decisão de acesso.
import type { DecisaoDeAcesso } from './acesso.ts'
import { problemaDoBack, type PedidoDoDuplo, type RespostaDoDuplo } from './http.ts'
import type { Estado, Sessao, Usuario } from './tipos.ts'
import type { Aleatorio } from './util.ts'

export interface Configuracao {
  /** App:Origem do back: a origem aceita nos POST e a base dos links por e-mail. */
  origem: string
  /** Multiplica o relógio da leitura (DUPLO_VELOCIDADE). */
  velocidade: number
  /** Pedidos de login por minuto por endereço (DUPLO_LIMITE_LOGIN; o back usa 5). */
  limiteLogin: number
  /** Rotas e campos que ainda não existem em back nenhum (DUPLO_LACUNAS): o back corrigido que as telas esperam. */
  lacunas: boolean
  /**
   * Com as lacunas desligadas, qual back vivo imitar (DUPLO_BACK): o da dev (d4f1cdb, padrão) ou o da demonstração
   * (origin/arthur-correcoes-back), que não tem nada de d4f1cdb e tem as correções R4-1 e R2-2.
   */
  back: BackVivo
  /** Atributo Secure no cookie (o compose de desenvolvimento do back desliga, como aqui por padrão). */
  cookieSeguro: boolean
}

export type BackVivo = 'dev' | 'demonstracao'

/** Responde com o que o back da dev já tem (rotas e campos de d4f1cdb): com as lacunas, e no modo dev. */
export function temODaDev(config: Configuracao): boolean {
  return config.lacunas || config.back === 'dev'
}

/** Responde como o back da demonstração: sem nada de d4f1cdb, com a unidade do catálogo e as leituras de quem confirma. */
export function ehADemonstracao(config: Configuracao): boolean {
  return !config.lacunas && config.back === 'demonstracao'
}

export interface PedidoDeEnvio {
  cenario: string
  recusa: string | null
}

export interface Contexto {
  estado: Estado
  config: Configuracao
  agora: number
  pedido: PedidoDoDuplo
  consulta: URLSearchParams
  parametros: Readonly<Record<string, string>>
  /** Corpo JSON já lido pelos campos da rota ({} quando a rota não tem corpo). */
  corpo: Readonly<Record<string, string | number | boolean | null>>
  usuario: Usuario | null
  sessao: Sessao | null
  /** O valor do cookie (o código do dia é salgado com ele). */
  tokenDaSessao: string | null
  /** Decisão do filtro de criança. Nas rotas sem criança, negado e vazio. */
  acesso: DecisaoDeAcesso
  criancaId: string
  traceId: string
  aleatorio: Aleatorio
  imagens: Readonly<Record<string, Uint8Array>>
  novoId(): string
  avisar(canal: 'email' | 'sms', para: string, texto: string): void
  /** O cenário pedido em /__duplo/proximo-envio, que vale para um envio só. */
  consumirProximoEnvio(): PedidoDeEnvio | null
}

/** A pessoa da sessão. Só chamado em rota que exige sessão: o núcleo já respondeu 401 antes. */
export function quem(ctx: Contexto): Usuario {
  if (!ctx.usuario) throw new Error('rota com sessão chamada sem sessão')
  return ctx.usuario
}

export function problema(ctx: Contexto, status: number, codigo: string, titulo: string): RespostaDoDuplo {
  return problemaDoBack(status, codigo, titulo, ctx.traceId)
}

/** Problems.NotFound: o mesmo 404 para "não existe" e "sem permissão". */
export function naoEncontrado(ctx: Contexto): RespostaDoDuplo {
  return problemaDoBack(404, 'nao_encontrado', 'Não encontrado.', ctx.traceId)
}

export function texto(ctx: Contexto, campo: string): string | null {
  const valor = ctx.corpo[campo]
  return typeof valor === 'string' ? valor : null
}

export function numero(ctx: Contexto, campo: string): number | null {
  const valor = ctx.corpo[campo]
  return typeof valor === 'number' ? valor : null
}

export function booleano(ctx: Contexto, campo: string): boolean | null {
  const valor = ctx.corpo[campo]
  return typeof valor === 'boolean' ? valor : null
}
