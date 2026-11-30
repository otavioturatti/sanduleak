// O fim da sessão nesta aba, venha de onde vier: "Sair", a saída por falta de uso, a saída em outra aba ou um 401.
// Nada da conta que saiu pode sobrar na aba para a próxima: a memória das consultas, o que as telas guardam fora
// dela (registrado em api/aoSair.ts) e o instante do último uso. E o texto que alguém escrevia não some sem aviso:
// quando a sessão cai sem a tela ter perguntado antes, a tela de entrar diz que ele não foi guardado.
import type { QueryClient } from '@tanstack/react-query'
import { useEffect, useSyncExternalStore } from 'react'
import { limparAoSair } from '../api/aoSair.ts'
import { esquecerUltimoUso } from '../sessao/entreAbas.ts'

/**
 * sair: "Sair", na tela de sair. falta_de_uso: o relógio da escola fechou (o aviso veio antes). outra_aba: outra aba
 * saiu ou entrou com outra conta. sessao_caiu: um pedido voltou 401.
 */
export type MotivoDoFim = 'sair' | 'falta_de_uso' | 'outra_aba' | 'sessao_caiu'

export interface FimDaSessao {
  motivo: MotivoDoFim
  /** Havia texto escrito e não guardado quando a sessão caiu. */
  perdeuTexto: boolean
}

// ---------------------------------------------------------------------------------------------
// O texto que ainda não foi guardado
// ---------------------------------------------------------------------------------------------

const rascunhos = new Set<symbol>()
const ouvintes = new Set<() => void>()

function avisar(): void {
  for (const ouvinte of ouvintes) ouvinte()
}

function assinar(ouvinte: () => void): () => void {
  ouvintes.add(ouvinte)
  return () => {
    ouvintes.delete(ouvinte)
  }
}

export function haTextoNaoGuardado(): boolean {
  return rascunhos.size > 0
}

/**
 * A tela diz que tem texto escrito e não guardado (uma observação começada). O aviso de saída por falta de uso diz
 * que ele se perde, e a tela de entrar avisa quando a sessão caiu sem pergunta. Só o fato vai para cá, nunca o texto.
 */
export function useTextoNaoGuardado(temTexto: boolean): void {
  useEffect(() => {
    if (!temTexto) return
    const marca = Symbol('rascunho')
    rascunhos.add(marca)
    avisar()
    return () => {
      rascunhos.delete(marca)
      avisar()
    }
  }, [temTexto])
}

export function useHaTextoNaoGuardado(): boolean {
  return useSyncExternalStore(assinar, haTextoNaoGuardado, () => false)
}

// ---------------------------------------------------------------------------------------------
// Encerrar
// ---------------------------------------------------------------------------------------------

let ultimoFim: FimDaSessao | null = null

/**
 * Apaga desta aba tudo o que era da conta: as limpezas que as telas registraram, a memória das consultas (leituras e
 * escritas) e o instante do último uso. Quem chama leva a pessoa para /entrar logo depois.
 */
export function encerrarNaAba(motivo: MotivoDoFim, consultas: QueryClient): void {
  ultimoFim = { motivo, perdeuTexto: haTextoNaoGuardado() }
  limparAoSair()
  consultas.clear()
  esquecerUltimoUso()
}

/** Como a última sessão desta aba terminou (nulo: não terminou desde que a aba abriu). Não apaga: veja `esquecerFimDaSessao`. */
export function verFimDaSessao(): FimDaSessao | null {
  return ultimoFim
}

export function esquecerFimDaSessao(): void {
  ultimoFim = null
}

/**
 * O estado da navegação que tira a pessoa da tela porque a sessão acabou (ou outra conta entrou). Tela que pergunta
 * antes de sair ("Sair sem guardar?") deixa passar: a pergunta já não teria como guardar nada.
 */
export const SAIDA_DA_SESSAO = { saidaDaSessao: true } as const

export function ehSaidaDaSessao(estado: unknown): boolean {
  return typeof estado === 'object' && estado !== null && (estado as { saidaDaSessao?: unknown }).saidaDaSessao === true
}

// ---------------------------------------------------------------------------------------------
// A saída que o back ainda não confirmou
// ---------------------------------------------------------------------------------------------

let saidaPendente = false
const ouvintesDaSaida = new Set<() => void>()

/**
 * A saída por falta de uso tira a pessoa da tela antes de o back fechar a sessão. Se o pedido de sair falhar (rede),
 * o cookie continua valendo e quem abrir /criancas depois entraria na conta: a tela de entrar diz isso e tenta sair de
 * novo. Só o fato fica aqui, na memória da aba.
 */
export function marcarSaidaPendente(pendente: boolean): void {
  if (saidaPendente === pendente) return
  saidaPendente = pendente
  for (const ouvinte of ouvintesDaSaida) ouvinte()
}

export function haSaidaPendente(): boolean {
  return saidaPendente
}

export function useSaidaPendente(): boolean {
  return useSyncExternalStore(
    (ouvinte) => {
      ouvintesDaSaida.add(ouvinte)
      return () => {
        ouvintesDaSaida.delete(ouvinte)
      }
    },
    haSaidaPendente,
    () => false,
  )
}

/** A tela de entrar avisa do texto perdido só quando ninguém perguntou antes (o aviso de falta de uso já disse). */
export function avisarTextoPerdido(fim: FimDaSessao | null): boolean {
  return fim !== null && fim.perdeuTexto && fim.motivo !== 'falta_de_uso'
}
