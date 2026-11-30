// Apoio dos testes do duplo: um núcleo com relógio de mentira e um cliente que guarda o cookie como o navegador.
// Os testes falam com o núcleo direto (sem rede), pelo mesmo formato de pedido que o servidor usa.
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { PESSOAS, type ChaveDaPessoa } from './cenarios.ts'
import type { RespostaDoDuplo } from './http.ts'
import { criarNucleo, type Nucleo, type OpcoesDoNucleo } from './nucleo.ts'

export const ORIGEM = 'http://localhost:5173'
/** Instante inicial do relógio de mentira (meio da tarde em Brasília, longe da virada do dia). */
export const INICIO = Date.parse('2026-11-26T15:00:00Z')

let acervo: Record<string, Uint8Array> | null = null
export function lerAcervo(): Record<string, Uint8Array> {
  if (acervo) return acervo
  const pasta = join(fileURLToPath(new URL('.', import.meta.url)), 'acervo')
  acervo = {}
  for (const nome of readdirSync(pasta)) if (nome.endsWith('.png')) acervo[nome] = readFileSync(join(pasta, nome))
  for (const nome of readdirSync(join(pasta, 'miniaturas'))) {
    if (nome.endsWith('.png')) acervo[`miniaturas/${nome}`] = readFileSync(join(pasta, 'miniaturas', nome))
  }
  return acervo
}

export interface Duplo {
  nucleo: Nucleo
  /** Adianta o relógio de base (o mesmo efeito de /__duplo/relogio). */
  avancar(ms: number): void
}

export function novoDuplo(opcoes: Partial<OpcoesDoNucleo> = {}): Duplo {
  let agora = INICIO
  const nucleo = criarNucleo({ relogio: () => agora, imagens: lerAcervo(), ...opcoes })
  return {
    nucleo,
    avancar(ms) {
      agora += ms
    },
  }
}

export interface Resposta {
  status: number
  cabecalhos: Record<string, string | string[]>
  bytes: Uint8Array
  texto: string
  /** O corpo como JSON (lança erro se não for). */
  json(): any
}

function embrulhar(saida: RespostaDoDuplo): Resposta {
  const texto = Buffer.from(saida.corpo).toString('utf8')
  return { status: saida.status, cabecalhos: saida.cabecalhos, bytes: saida.corpo, texto, json: () => JSON.parse(texto) }
}

export interface OpcoesDoPedido {
  /** Corpo: objeto vira JSON; Uint8Array vai como está. */
  corpo?: unknown
  cabecalhos?: Record<string, string>
  /** Sem Origin (para testar o 403). */
  semOrigem?: boolean
}

/** Um navegador: guarda o cookie de sessão e manda Origin nos métodos que mudam dado. */
export class Cliente {
  cookie: string | null = null
  readonly nucleo: Nucleo
  readonly endereco: string

  constructor(nucleo: Nucleo, endereco = '127.0.0.1') {
    this.nucleo = nucleo
    this.endereco = endereco
  }

  /** Caminho começando em /api, /__duplo ou relativo a /api/v1. */
  pedir(metodo: string, caminho: string, opcoes: OpcoesDoPedido = {}): Resposta {
    const completo = caminho.startsWith('/api') || caminho.startsWith('/__duplo') ? caminho : `/api/v1${caminho}`
    const cabecalhos: Record<string, string> = { accept: 'application/json, application/problem+json' }
    let corpo: Uint8Array = new Uint8Array(0)
    if (opcoes.corpo instanceof Uint8Array) {
      corpo = opcoes.corpo
    } else if (opcoes.corpo !== undefined) {
      corpo = Buffer.from(JSON.stringify(opcoes.corpo), 'utf8')
      cabecalhos['content-type'] = 'application/json'
    }
    if (corpo.length > 0) cabecalhos['content-length'] = String(corpo.length)
    if (!opcoes.semOrigem && metodo !== 'GET') cabecalhos['origin'] = ORIGEM
    if (this.cookie) cabecalhos['cookie'] = `sdlk_sessao=${this.cookie}`
    Object.assign(cabecalhos, opcoes.cabecalhos ?? {})
    const resposta = embrulhar(
      this.nucleo.atender({ metodo, caminho: completo, cabecalhos, corpo, endereco: this.endereco }),
    )
    const novo = resposta.cabecalhos['set-cookie']
    if (typeof novo === 'string') {
      const valor = /^sdlk_sessao=([^;]*)/.exec(novo)?.[1] ?? ''
      this.cookie = valor === '' ? null : valor
    }
    return resposta
  }

  get(caminho: string, opcoes?: OpcoesDoPedido): Resposta {
    return this.pedir('GET', caminho, opcoes)
  }

  post(caminho: string, corpo?: unknown, opcoes: OpcoesDoPedido = {}): Resposta {
    return this.pedir('POST', caminho, { ...opcoes, corpo })
  }
}

/** Os avisos da caixa de saída, do mais novo ao mais antigo (GET /__duplo/caixa). */
export function caixa(nucleo: Nucleo): { arquivo: string; para: string; texto: string; criadoEm: string }[] {
  return new Cliente(nucleo).get('/__duplo/caixa').json().items
}

export function ultimoAvisoPara(nucleo: Nucleo, para: string): string {
  const aviso = caixa(nucleo).find((a) => a.para === para)
  if (!aviso) throw new Error(`nenhum aviso para ${para}`)
  return aviso.texto
}

export function tokenDoLink(texto: string): string {
  const token = /#t=([A-Za-z0-9_-]+)/.exec(texto)?.[1]
  if (!token) throw new Error(`aviso sem link: ${texto}`)
  return token
}

export function codigoDoAviso(texto: string): string {
  const codigo = /(\d{6})/.exec(texto)?.[1]
  if (!codigo) throw new Error(`aviso sem código: ${texto}`)
  return codigo
}

/** Entra como uma das pessoas fixas, pelo aparelho já confiável dela (204 direto, sem código por SMS). */
export function entrar(nucleo: Nucleo, chave: ChaveDaPessoa): Cliente {
  const pessoa = PESSOAS[chave]
  const cliente = new Cliente(nucleo)
  const link = cliente.post('/auth/link', { email: pessoa.email, celular: pessoa.celular })
  if (link.status !== 202) throw new Error(`pedir link deu ${link.status}`)
  const token = tokenDoLink(ultimoAvisoPara(nucleo, pessoa.email))
  const confirmacao = cliente.post('/auth/link/confirm', { token, deviceId: pessoa.aparelhoConfiavel })
  if (confirmacao.status !== 204 || !cliente.cookie) throw new Error(`confirmar link deu ${confirmacao.status}`)
  return cliente
}

/** Um PDF mínimo e fictício para enviar como laudo. */
export function pdfFicticio(pista = ''): Uint8Array {
  return Buffer.from(`%PDF-1.4\n% documento ficticio de teste ${pista}\n%%EOF\n`, 'latin1')
}

/** Confirma o código do dia na sessão do cliente (para os downloads). */
export function confirmarCodigoDoDia(nucleo: Nucleo, cliente: Cliente, celular: string): void {
  const pedido = cliente.post('/auth/step-up', {})
  if (pedido.status !== 202) throw new Error(`pedir código do dia deu ${pedido.status}`)
  const codigo = codigoDoAviso(ultimoAvisoPara(nucleo, celular))
  const confirmado = cliente.post('/auth/step-up', { codigo })
  if (confirmado.status !== 204) throw new Error(`confirmar código do dia deu ${confirmado.status}`)
}

/** Envia um laudo pelo cenário pedido e devolve o documentId. */
export function enviarLaudo(cliente: Cliente, criancaId: string, cenario: string): string {
  const pedido = cliente.post('/__duplo/proximo-envio', { cenario })
  if (pedido.status !== 204) throw new Error(`proximo-envio deu ${pedido.status}`)
  const envio = cliente.post(`/children/${criancaId}/documents`, pdfFicticio(), { cabecalhos: { 'content-type': 'application/pdf' } })
  if (envio.status !== 202) throw new Error(`envio deu ${envio.status}: ${envio.texto}`)
  return envio.json().documentId
}

/** Corpo de problema sem o traceId, que muda a cada pedido. */
export function semTraceId(resposta: Resposta): Record<string, unknown> {
  const corpo = { ...resposta.json() }
  delete corpo.traceId
  return corpo
}
