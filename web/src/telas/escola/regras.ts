// Os limites da observação são os do back (EscreverObservacao.cs): tema de 1 a 100 caracteres e texto de 1 a
// 1.000, contados depois de tirar os espaços das pontas. A tela conta do mesmo jeito, para nunca mandar o que o
// back recusaria, e nunca corta o que foi escrito: quem escreveu decide o que tirar.
import { contarCaracteres } from '../../ui/index.ts'

export const LIMITE_DO_TEMA = 100
export const LIMITE_DO_TEXTO = 1000

export interface ConferenciaDaObservacao {
  temaVazio: boolean
  textoVazio: boolean
  /** Quantos caracteres passaram do limite (0: dentro). */
  temaPassou: number
  textoPassou: number
}

export function conferirObservacao(tema: string, texto: string): ConferenciaDaObservacao {
  const noTema = contarCaracteres(tema)
  const noTexto = contarCaracteres(texto)
  return {
    temaVazio: noTema === 0,
    textoVazio: noTexto === 0,
    temaPassou: Math.max(0, noTema - LIMITE_DO_TEMA),
    textoPassou: Math.max(0, noTexto - LIMITE_DO_TEXTO),
  }
}

const numero = new Intl.NumberFormat('pt-BR')

/**
 * O que falta cortar para "Guardar observação" voltar a funcionar, dito junto do botão desligado.
 * `curto` é a versão da doca do telefone. Nulo: nada passou do limite.
 */
export function oQueCortar(conferencia: ConferenciaDaObservacao, curto = false): string | null {
  const { temaPassou, textoPassou } = conferencia
  const n = (quantos: number) => `${numero.format(quantos)} ${quantos === 1 ? 'caractere' : 'caracteres'}`
  if (textoPassou > 0 && temaPassou > 0) {
    return curto ? 'Corte no texto e no tema' : `Corte ${n(textoPassou)} do texto e ${n(temaPassou)} do tema para guardar.`
  }
  if (textoPassou > 0) return curto ? `Corte ${n(textoPassou)}` : `Corte ${n(textoPassou)} para guardar.`
  if (temaPassou > 0) return curto ? 'Corte o tema' : `Corte ${n(temaPassou)} do tema para guardar.`
  return null
}

/** Escrita começada: o que se perderia ao sair sem guardar. */
export function temTextoNaoGuardado(tema: string, texto: string): boolean {
  return tema.trim() !== '' || texto.trim() !== ''
}

/** O que foi mandado ao back numa tentativa de guardar: o tema e o texto como foram (sem as pontas) e quando. */
export interface PedidoDaObservacao {
  tema: string
  texto: string
  /** Instante (ms) da primeira tentativa. */
  desde: number
}

/** O relógio do back e o desta máquina podem divergir: a observação guardada pode trazer uma hora um pouco antes. */
export const FOLGA_DO_RELOGIO_MS = 5 * 60_000

/**
 * Depois de uma falha sem resposta clara, a observação pode ter sido guardada. Antes de mandar de novo, a tela busca
 * as observações e procura esta: da própria conta, com o mesmo tema e o mesmo texto, guardada depois da primeira
 * tentativa. Achou: não manda de novo (seriam duas iguais, que ninguém pode apagar).
 */
export function acharGuardada<T extends { daMinhaConta: boolean; tema: string; texto: string; criadaEm: string }>(
  observacoes: readonly T[],
  pedido: PedidoDaObservacao,
): T | null {
  return (
    observacoes.find(
      (o) =>
        o.daMinhaConta &&
        o.tema.trim() === pedido.tema &&
        o.texto.trim() === pedido.texto &&
        Date.parse(o.criadaEm) >= pedido.desde - FOLGA_DO_RELOGIO_MS,
    ) ?? null
  )
}
