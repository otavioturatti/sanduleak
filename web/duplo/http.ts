// A borda HTTP do núcleo: pedido já lido, resposta pronta, e as convenções do ASP.NET que o back herda.
// Sem rede aqui: o servidor (servidor.ts) só copia isto para o node:http.
import { PREFIXO_DE_ERRO } from '../contrato/codigos.ts'

export interface PedidoDoDuplo {
  metodo: string
  /** Caminho com a consulta, como veio na linha do pedido (por exemplo /api/v1/me/children?cursor=x). */
  caminho: string
  /** Cabeçalhos com o nome em minúsculas, como o node:http entrega. */
  cabecalhos: Readonly<Record<string, string | string[] | undefined>>
  corpo: Uint8Array
  /** Endereço de quem pediu (o limite de login é por endereço). */
  endereco: string
}

export interface RespostaDoDuplo {
  status: number
  cabecalhos: Record<string, string | string[]>
  corpo: Uint8Array
}

const VAZIO = new Uint8Array(0)

export function cabecalho(pedido: PedidoDoDuplo, nome: string): string | undefined {
  const valor = pedido.cabecalhos[nome.toLowerCase()]
  return Array.isArray(valor) ? valor.join(', ') : valor
}

/**
 * JSON como o System.Text.Json escreve com o codificador padrão do ASP.NET: fora do ASCII básico e os caracteres
 * sensíveis a HTML (< > & ' " + `) saem como \uXXXX dentro dos textos. Depois do JSON.parse, o valor é o mesmo.
 */
export function textoJson(valor: unknown): string {
  const bruto = JSON.stringify(valor)
  let saida = ''
  let dentro = false
  for (let i = 0; i < bruto.length; i++) {
    const c = bruto.charAt(i)
    if (!dentro) {
      saida += c
      if (c === '"') dentro = true
      continue
    }
    if (c === '\\') {
      const proximo = bruto.charAt(i + 1)
      saida += proximo === '"' ? '\\u0022' : c + proximo
      i++
      continue
    }
    if (c === '"') {
      saida += c
      dentro = false
      continue
    }
    const codigo = c.charCodeAt(0)
    saida += codigo > 0x7e || "<>&'+`".includes(c) ? `\\u${codigo.toString(16).toUpperCase().padStart(4, '0')}` : c
  }
  return saida
}

function bytes(texto: string): Uint8Array {
  return Buffer.from(texto, 'utf8')
}

/** 200/201/202 com corpo JSON (Results.Ok, Created, Accepted). */
export function json(status: number, valor: unknown, extras: Record<string, string> = {}): RespostaDoDuplo {
  return { status, cabecalhos: { 'content-type': 'application/json; charset=utf-8', ...extras }, corpo: bytes(textoJson(valor)) }
}

/** Resposta sem corpo (204, ou 202 do Results.Accepted() sem valor). */
export function semCorpo(status: number, extras: Record<string, string | string[]> = {}): RespostaDoDuplo {
  return { status, cabecalhos: { ...extras }, corpo: VAZIO }
}

export function arquivo(conteudo: Uint8Array, tipo: string, extras: Record<string, string> = {}): RespostaDoDuplo {
  return { status: 200, cabecalhos: { 'content-type': tipo, ...extras }, corpo: conteudo }
}

/** Content-Disposition do Results.File com nome de download (FileResultHelper.SetContentDispositionHeader). */
export function anexo(nome: string): string {
  return `attachment; filename=${nome}; filename*=UTF-8''${encodeURIComponent(nome)}`
}

/** Erro do próprio back (Shared/Problems.cs): problem+json com o código no `type`. */
export function problemaDoBack(status: number, codigo: string, titulo: string, traceId: string): RespostaDoDuplo {
  return {
    status,
    cabecalhos: { 'content-type': 'application/problem+json' },
    corpo: bytes(textoJson({ type: PREFIXO_DE_ERRO + codigo, title: titulo, status, traceId })),
  }
}

/** ProblemDetailsDefaults do ASP.NET: `type` e título em inglês por status. */
const PADROES_DO_FRAMEWORK: Readonly<Record<number, readonly [string, string]>> = {
  400: ['https://tools.ietf.org/html/rfc9110#section-15.5.1', 'Bad Request'],
  401: ['https://tools.ietf.org/html/rfc9110#section-15.5.2', 'Unauthorized'],
  403: ['https://tools.ietf.org/html/rfc9110#section-15.5.4', 'Forbidden'],
  404: ['https://tools.ietf.org/html/rfc9110#section-15.5.5', 'Not Found'],
  405: ['https://tools.ietf.org/html/rfc9110#section-15.5.6', 'Method Not Allowed'],
  406: ['https://tools.ietf.org/html/rfc9110#section-15.5.7', 'Not Acceptable'],
  408: ['https://tools.ietf.org/html/rfc9110#section-15.5.9', 'Request Timeout'],
  409: ['https://tools.ietf.org/html/rfc9110#section-15.5.10', 'Conflict'],
  412: ['https://tools.ietf.org/html/rfc9110#section-15.5.13', 'Precondition Failed'],
  415: ['https://tools.ietf.org/html/rfc9110#section-15.5.16', 'Unsupported Media Type'],
  422: ['https://tools.ietf.org/html/rfc4918#section-11.2', 'Unprocessable Entity'],
  426: ['https://tools.ietf.org/html/rfc9110#section-15.5.22', 'Upgrade Required'],
  429: ['https://tools.ietf.org/html/rfc6585#section-4', 'Too Many Requests'],
  500: ['https://tools.ietf.org/html/rfc9110#section-15.6.1', 'An error occurred while processing your request.'],
  502: ['https://tools.ietf.org/html/rfc9110#section-15.6.3', 'Bad Gateway'],
  503: ['https://tools.ietf.org/html/rfc9110#section-15.6.4', 'Service Unavailable'],
  504: ['https://tools.ietf.org/html/rfc9110#section-15.6.5', 'Gateway Timeout'],
}

const FRASES: Readonly<Record<number, string>> = {
  400: 'Bad Request',
  401: 'Unauthorized',
  404: 'Not Found',
  405: 'Method Not Allowed',
  415: 'Unsupported Media Type',
  429: 'Too Many Requests',
  500: 'Internal Server Error',
}

/** O pedido aceita JSON? (DefaultProblemDetailsWriter.CanWrite: sem Accept, ou Accept com JSON, ou curinga.) */
function aceitaJson(accept: string | undefined): boolean {
  if (accept === undefined || accept.trim() === '') return true
  return accept
    .split(',')
    .map((parte) => (parte.split(';')[0] ?? '').trim().toLowerCase())
    .some((tipo) => ['*/*', 'application/*', 'application/json', 'application/problem+json'].includes(tipo))
}

/**
 * Erro escrito pelo próprio ASP.NET (UseStatusCodePages com AddProblemDetails): 401 do desafio de autenticação,
 * 429 do limitador, 404 de rota que não existe, 405, 400 e 415 do model binding. Sem código do back no `type`.
 * Se o Accept não aceita JSON, sai o texto simples do StatusCodePages.
 */
export function problemaDoFramework(
  status: number,
  traceId: string,
  accept: string | undefined,
  extras: Record<string, string> = {},
): RespostaDoDuplo {
  if (!aceitaJson(accept)) {
    const frase = FRASES[status]
    return {
      status,
      cabecalhos: { 'content-type': 'text/plain', ...extras },
      corpo: bytes(`Status Code: ${status}${frase ? `; ${frase}` : ''}`),
    }
  }
  const padrao = PADROES_DO_FRAMEWORK[status]
  const corpo = padrao ? { type: padrao[0], title: padrao[1], status, traceId } : { status, traceId }
  return { status, cabecalhos: { 'content-type': 'application/problem+json', ...extras }, corpo: bytes(textoJson(corpo)) }
}

// ------------------------------------------------------------------------------------------------
// Cookie de sessão (Identity/SessionIssuer.cs e Sair.cs)
// ------------------------------------------------------------------------------------------------

export const NOME_DO_COOKIE = 'sdlk_sessao'

/** Set-Cookie como o ASP.NET escreve: atributos em minúsculas, sem Domain. Secure só quando pedido. */
export function cookieDeSessao(valor: string, venceEm: number, seguro: boolean): string {
  return `${NOME_DO_COOKIE}=${valor}; expires=${new Date(venceEm).toUTCString()}; path=/${seguro ? '; secure' : ''}; samesite=strict; httponly`
}

export function cookieApagado(seguro: boolean): string {
  return `${NOME_DO_COOKIE}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/${seguro ? '; secure' : ''}; samesite=strict; httponly`
}

export function lerCookies(pedido: PedidoDoDuplo): Map<string, string> {
  const cookies = new Map<string, string>()
  for (const parte of (cabecalho(pedido, 'cookie') ?? '').split(';')) {
    const igual = parte.indexOf('=')
    if (igual <= 0) continue
    const nome = parte.slice(0, igual).trim()
    if (!cookies.has(nome)) cookies.set(nome, parte.slice(igual + 1).trim())
  }
  return cookies
}

// ------------------------------------------------------------------------------------------------
// Corpo JSON como o model binding das minimal APIs (RequestDelegateFactory, opções Web do System.Text.Json).
// ------------------------------------------------------------------------------------------------

export type TipoDeCampo = 'texto' | 'decimal' | 'booleano'

export type CorpoLido = { ok: true; valores: Record<string, string | number | boolean | null> } | { ok: false; status: 400 | 415 }

function ehJson(contentType: string | undefined): boolean {
  const tipo = (contentType?.split(';')[0] ?? '').trim().toLowerCase()
  return tipo === 'application/json' || /^[a-z0-9.+-]+\/[a-z0-9.-]+\+json$/.test(tipo)
}

const NUMERO_JSON = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?$/

/**
 * Corpo obrigatório (record não anulável no handler): sem corpo, 400; corpo que não é JSON, 415; JSON quebrado,
 * `null` ou de outro tipo, 400. Nomes sem diferença de maiúsculas; número aceito também como texto (opções Web).
 */
export function lerCorpoJson(pedido: PedidoDoDuplo, campos: Readonly<Record<string, TipoDeCampo>>): CorpoLido {
  if (pedido.corpo.length === 0) return { ok: false, status: 400 }
  if (!ehJson(cabecalho(pedido, 'content-type'))) return { ok: false, status: 415 }
  let bruto: unknown
  try {
    bruto = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(pedido.corpo))
  } catch {
    return { ok: false, status: 400 }
  }
  if (typeof bruto !== 'object' || bruto === null || Array.isArray(bruto)) return { ok: false, status: 400 }

  const valores: Record<string, string | number | boolean | null> = {}
  for (const [nome, tipo] of Object.entries(campos)) {
    let valor: unknown = null
    for (const [chave, v] of Object.entries(bruto)) if (chave.toLowerCase() === nome.toLowerCase()) valor = v
    if (valor === null || valor === undefined) {
      valores[nome] = null
    } else if (tipo === 'texto') {
      if (typeof valor !== 'string') return { ok: false, status: 400 }
      valores[nome] = valor
    } else if (tipo === 'booleano') {
      // bool? do System.Text.Json: só true ou false; texto "true" não passa.
      if (typeof valor !== 'boolean') return { ok: false, status: 400 }
      valores[nome] = valor
    } else if (typeof valor === 'number') {
      valores[nome] = valor
    } else if (typeof valor === 'string' && NUMERO_JSON.test(valor)) {
      valores[nome] = Number(valor)
    } else {
      return { ok: false, status: 400 }
    }
  }
  return { ok: true, valores }
}

// ------------------------------------------------------------------------------------------------
// Formulário (Request.HasFormContentType e ReadFormAsync)
// ------------------------------------------------------------------------------------------------

export interface ArquivoDoFormulario {
  bytes: Uint8Array
  tipo: string | null
}

export interface Formulario {
  campos: Map<string, string[]>
  arquivos: Map<string, ArquivoDoFormulario[]>
}

export type FormularioLido = { tipo: 'ok'; formulario: Formulario } | { tipo: 'nao_e_formulario' } | { tipo: 'quebrado' }

export function lerFormulario(pedido: PedidoDoDuplo): FormularioLido {
  const contentType = cabecalho(pedido, 'content-type') ?? ''
  const tipo = (contentType.split(';')[0] ?? '').trim().toLowerCase()
  const formulario: Formulario = { campos: new Map(), arquivos: new Map() }
  const juntar = <T>(mapa: Map<string, T[]>, chave: string, valor: T) => mapa.set(chave, [...(mapa.get(chave) ?? []), valor])

  if (tipo === 'application/x-www-form-urlencoded') {
    for (const [chave, valor] of new URLSearchParams(Buffer.from(pedido.corpo).toString('utf8'))) juntar(formulario.campos, chave, valor)
    return { tipo: 'ok', formulario }
  }
  if (tipo !== 'multipart/form-data') return { tipo: 'nao_e_formulario' }

  const fronteira = /boundary=(?:"([^"]+)"|([^;]+))/i.exec(contentType)
  const marca = (fronteira?.[1] ?? fronteira?.[2] ?? '').trim()
  if (marca === '') return { tipo: 'quebrado' }
  const corpo = Buffer.from(pedido.corpo.buffer, pedido.corpo.byteOffset, pedido.corpo.byteLength)
  const delimitador = Buffer.from(`--${marca}`)
  const separador = Buffer.from(`\r\n--${marca}`)
  let posicao = corpo.indexOf(delimitador)
  if (posicao < 0) return { tipo: 'quebrado' }
  for (;;) {
    posicao += delimitador.length
    if (corpo.subarray(posicao, posicao + 2).toString('latin1') === '--') break
    if (corpo[posicao] !== 13 || corpo[posicao + 1] !== 10) return { tipo: 'quebrado' }
    posicao += 2
    const fimDosCabecalhos = corpo.indexOf('\r\n\r\n', posicao)
    if (fimDosCabecalhos < 0) return { tipo: 'quebrado' }
    const cabecalhos = corpo.subarray(posicao, fimDosCabecalhos).toString('utf8')
    const inicio = fimDosCabecalhos + 4
    const fim = corpo.indexOf(separador, inicio)
    if (fim < 0) return { tipo: 'quebrado' }
    const conteudo = corpo.subarray(inicio, fim)
    const disposicao = /^content-disposition:(.*)$/im.exec(cabecalhos)?.[1] ?? ''
    const nome = /\bname="([^"]*)"/i.exec(disposicao)?.[1] ?? /\bname=([^;\s]+)/i.exec(disposicao)?.[1]
    const nomeDoArquivo = /\bfilename\*?=("?)([^";]*)\1/i.exec(disposicao)?.[2] ?? ''
    const tipoDoArquivo = /^content-type:(.*)$/im.exec(cabecalhos)?.[1]?.trim() ?? null
    if (nome !== undefined) {
      if (nomeDoArquivo !== '') juntar(formulario.arquivos, nome, { bytes: Uint8Array.from(conteudo), tipo: tipoDoArquivo })
      else juntar(formulario.campos, nome, conteudo.toString('utf8'))
    }
    posicao = fim + 2
  }
  return { tipo: 'ok', formulario }
}
