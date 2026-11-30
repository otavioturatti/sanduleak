// Utilitários puros do duplo: identificadores, instantes no formato do back, hashes, cursor e textos.
// Nada aqui lê o relógio do sistema: quem precisa de tempo recebe o instante pronto.
import { createHash } from 'node:crypto'

/** Fonte de bytes aleatórios. O núcleo recebe uma pronta (node:crypto no servidor, a mesma nos testes). */
export type Aleatorio = (quantidade: number) => Uint8Array

const MINUTO = 60_000
export const HORA = 60 * MINUTO
export const DIA = 24 * HORA

/** Uuid versão 7, como o Guid.CreateVersion7 do back: os 48 primeiros bits são o instante em milissegundos. */
export function uuidV7(instante: number, aleatorio: Aleatorio): string {
  const bytes = Uint8Array.from(aleatorio(16))
  let resto = Math.floor(instante)
  for (let i = 5; i >= 0; i--) {
    bytes[i] = resto % 256
    resto = Math.floor(resto / 256)
  }
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x70
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80
  return formatarGuid(Buffer.from(bytes).toString('hex'))
}

/** Uuid versão 4, para o protocolo do motor (o motor gera o dele). */
export function uuidV4(aleatorio: Aleatorio): string {
  const bytes = Uint8Array.from(aleatorio(16))
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80
  return formatarGuid(Buffer.from(bytes).toString('hex'))
}

function formatarGuid(hex: string): string {
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20, 32)}`
}

/**
 * Lê um Guid como o Guid.TryParse do .NET (formatos D, N, B e P, maiúsculas ou minúsculas).
 * Devolve na forma D minúscula, que é como o back escreve, ou nulo.
 */
export function lerGuid(texto: string): string | null {
  const limpo = texto.trim()
  const formas = [
    /^([0-9a-f]{8})-([0-9a-f]{4})-([0-9a-f]{4})-([0-9a-f]{4})-([0-9a-f]{12})$/i,
    /^\{([0-9a-f]{8})-([0-9a-f]{4})-([0-9a-f]{4})-([0-9a-f]{4})-([0-9a-f]{12})\}$/i,
    /^\(([0-9a-f]{8})-([0-9a-f]{4})-([0-9a-f]{4})-([0-9a-f]{4})-([0-9a-f]{12})\)$/i,
  ]
  for (const forma of formas) {
    const achado = forma.exec(limpo)
    if (achado) return achado.slice(1, 6).join('-').toLowerCase()
  }
  if (/^[0-9a-f]{32}$/i.test(limpo)) return formatarGuid(limpo.toLowerCase())
  return null
}

/** Guid sem hífens (formato N do .NET), usado no cursor e no nome dos arquivos de aviso. */
export function guidN(guid: string): string {
  return guid.replace(/-/g, '')
}

/**
 * Instante como o System.Text.Json escreve um DateTimeOffset em UTC: frações sem zeros à direita e "+00:00".
 * Exemplo: 2026-11-26T15:04:05.12+00:00.
 */
export function instante(ms: number): string {
  const iso = new Date(ms).toISOString()
  const [base, fracao = ''] = iso.slice(0, -1).split('.')
  const aparada = fracao.replace(/0+$/, '')
  return `${base}${aparada ? `.${aparada}` : ''}+00:00`
}

/** Dia (AAAA-MM-DD) em UTC, como DateOnly.FromDateTime(agora.UtcDateTime). */
export function diaUtc(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10)
}

/** Dia civil de Brasília (UTC-3 fixo, como o back). */
export function diaDeBrasilia(ms: number): string {
  return diaUtc(ms - 3 * HORA)
}

/** Data e hora de Brasília em dd/MM/yyyy HH:mm, para o PDF da linha do tempo. */
export function dataHoraDeBrasilia(ms: number): string {
  const iso = new Date(ms - 3 * HORA).toISOString()
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)} ${iso.slice(11, 16)}`
}

/** AAAA-MM-DD para dd/MM/yyyy. */
export function diaBrasileiro(dia: string): string {
  return `${dia.slice(8, 10)}/${dia.slice(5, 7)}/${dia.slice(0, 4)}`
}

/** Milissegundos da meia-noite UTC de um dia AAAA-MM-DD. */
export function msDoDia(dia: string): number {
  return Date.parse(`${dia}T00:00:00Z`)
}

/** Confere AAAA-MM-DD como o DateOnly.TryParseExact("yyyy-MM-dd"): formato exato e data que existe. */
export function lerDia(texto: unknown): string | null {
  if (typeof texto !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(texto)) return null
  const ms = msDoDia(texto)
  if (Number.isNaN(ms) || diaUtc(ms) !== texto) return null
  if (Number(texto.slice(0, 4)) < 1) return null
  return texto
}

/** Hash SHA-256 em hexadecimal, como o back guarda tokens e códigos (só o hash). */
export function hash(texto: string): string {
  return createHash('sha256').update(texto, 'utf8').digest('hex')
}

export function base64Url(bytes: Uint8Array): string {
  return Buffer.from(bytes).toString('base64').replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_')
}

/** Token de link e de sessão: 32 bytes aleatórios em base64url (Secrets.NewToken). */
export function novoToken(aleatorio: Aleatorio): string {
  return base64Url(aleatorio(32))
}

/** Código de 6 dígitos com zeros à esquerda (Secrets.NewCode). */
export function novoCodigo(aleatorio: Aleatorio): string {
  const bytes = aleatorio(4)
  const numero = (((bytes[0] ?? 0) << 24) >>> 0) + ((bytes[1] ?? 0) << 16) + ((bytes[2] ?? 0) << 8) + (bytes[3] ?? 0)
  return String(numero % 1_000_000).padStart(6, '0')
}

/** Hash do código salgado com o segredo que o banco não guarda (Secrets.CodeHash). */
export function hashDoCodigo(segredo: string, codigo: string): string {
  return hash(`${segredo}:${codigo}`)
}

/** Secrets.CodeMatches: seis dígitos ASCII e hash igual. */
export function codigoConfere(segredo: string, codigo: unknown, guardado: string): boolean {
  return typeof codigo === 'string' && /^[0-9]{6}$/.test(codigo) && hashDoCodigo(segredo, codigo) === guardado
}

/** E-mail como ContactFormat.NormalizeEmail: aparado, minúsculo, até 254 e com formato simples. */
export function normalizarEmail(bruto: unknown): string | null {
  if (typeof bruto !== 'string') return null
  const email = bruto.trim().toLowerCase()
  return email.length <= 254 && /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) ? email : null
}

/** Celular como ContactFormat.NormalizePhone: 10 a 15 dígitos, "+" opcional. */
export function normalizarCelular(bruto: unknown): string | null {
  if (typeof bruto !== 'string') return null
  const celular = bruto.trim()
  return /^\+?[0-9]{10,15}$/.test(celular) ? celular : null
}

/** Formato do identificador do aparelho (ConfirmarLink.DeviceFormat). */
export const FORMATO_DO_APARELHO = /^[A-Za-z0-9_-]{1,64}$/

// Cursor (Shared/Cursor.cs): base64url de "<UtcTicks>:<guid N>". Ticks contam de 0001-01-01 em 100 ns.
const TICKS_ATE_1970 = 621_355_968_000_000_000n
export const TAMANHO_DA_PAGINA = 50

export function codificarCursor(ms: number, id: string): string {
  const ticks = BigInt(Math.floor(ms)) * 10_000n + TICKS_ATE_1970
  return base64Url(Buffer.from(`${ticks}:${guidN(id)}`, 'utf8'))
}

export function decodificarCursor(cursor: string | null): { ms: number; id: string } | null {
  if (cursor === null || cursor === '' || cursor.length > 100) return null
  if (!/^[A-Za-z0-9_-]*$/.test(cursor) || cursor.length % 4 === 1) return null
  const texto = Buffer.from(cursor.replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8')
  const partes = texto.split(':')
  if (partes.length !== 2 || !/^-?\d+$/.test(partes[0] ?? '') || !/^[0-9a-f]{32}$/i.test(partes[1] ?? '')) return null
  const ticks = BigInt(partes[0] ?? '0')
  const ms = Number((ticks - TICKS_ATE_1970) / 10_000n)
  return { ms, id: formatarGuid((partes[1] ?? '').toLowerCase()) }
}

/** Compara (instante, id) como o Postgres compara a tupla (timestamptz, uuid). */
export function compararPar(a: { ms: number; id: string }, b: { ms: number; id: string }): number {
  if (a.ms !== b.ms) return a.ms < b.ms ? -1 : 1
  return a.id < b.id ? -1 : a.id > b.id ? 1 : 0
}

/** Nome impresso contra o nome da criança (Exams/Leituras PatientName): sem acento, minúsculo, espaços únicos. */
export function nomeConfere(impresso: string | null, nomeDaCrianca: string): boolean | null {
  if (impresso === null) return null
  return normalizarNome(impresso) === normalizarNome(nomeDaCrianca)
}

function normalizarNome(texto: string): string {
  return texto
    .normalize('NFD')
    .replace(/\p{Mn}/gu, '')
    .toLowerCase()
    .split(' ')
    .filter((parte) => parte !== '')
    .join(' ')
}

/** Math.Round(valor, casas, MidpointRounding.AwayFromZero). */
export function arredondar(valor: number, casas: number): number {
  const fator = 10 ** casas
  const absoluto = Math.floor(Math.abs(valor) * fator + 0.5 + 1e-9) / fator
  return Math.sign(valor) * Number(absoluto.toFixed(casas))
}

/** Nome do arquivo de aviso como o FileNotificationSender: yyyyMMddHHmmssfff-<uuid v7 N>.txt. */
export function nomeDoArquivoDeAviso(ms: number, id: string): string {
  const iso = new Date(ms).toISOString()
  const carimbo = iso.slice(0, 23).replace(/[-T:.]/g, '')
  return `${carimbo}-${guidN(id)}.txt`
}
