import { createContext, useContext, useMemo, type ReactNode } from 'react'
import { Navigate, useParams } from 'react-router'
import type { Nivel } from '../../contrato/codigos.ts'
import { useCriancas, useEu } from '../api/consultas.ts'
import { ehErroDaApi } from '../api/erros.ts'
import type { CriancaDaLista, Eu } from '../api/modelos.ts'
import { Carregando } from './Carregando.tsx'
import { TelaDeFalha } from './TelaDeErro.tsx'

export interface ValorDaSessao {
  eu: Eu
  criancas: CriancaDaLista[]
}

const Contexto = createContext<ValorDaSessao | null>(null)

/**
 * Quem está usando e as crianças que acompanha. Só existe com a conta aberta: sem entrada (401), leva para
 * /entrar. Nenhum endereço de volta é guardado: entrar passa pelo link do e-mail, que abre outra página, e a lista
 * de crianças é sempre o começo (nada de endereço de volta que alguém possa trocar por um de fora).
 */
export function Sessao({ children }: { children?: ReactNode }) {
  const eu = useEu()
  const criancas = useCriancas()
  const valor = useMemo(
    () => (eu.data && criancas.data ? { eu: eu.data, criancas: criancas.data } : null),
    [eu.data, criancas.data],
  )

  const erro = eu.error ?? criancas.error
  if (erro) {
    if (ehErroDaApi(erro) && erro.tipo === 'sem_sessao') {
      return <Navigate to="/entrar" replace />
    }
    return (
      <TelaDeFalha
        erro={erro}
        aoTentarDeNovo={() => {
          void eu.refetch()
          void criancas.refetch()
        }}
      />
    )
  }
  if (!valor) return <Carregando emTelaCheia />
  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>
}

/** A sessão, quando a tela está dentro da Guarda; nula fora dela (o "não encontramos" de endereço errado). */
export function useSessaoSeHouver(): ValorDaSessao | null {
  return useContext(Contexto)
}

export function useSessao(): ValorDaSessao {
  const valor = useContext(Contexto)
  if (!valor) throw new Error('useSessao fora da Sessao: a rota precisa estar dentro da Guarda.')
  return valor
}

/** O que quem usa é na criança: o papel da estrela e o nível, para a tela decidir o que mostra. */
export type PapelNaCrianca = 'responsavel' | 'profissional' | 'escola' | 'visitante' | 'aguardando' | 'sem_acesso'

export interface PerfilNaCrianca {
  papel: PapelNaCrianca
  /** Só para profissional: tudo ou essencial. */
  nivel: Nivel | null
}

export function perfilNaCrianca(crianca: CriancaDaLista): PerfilNaCrianca {
  const { perfil, nivel } = crianca
  if (perfil === null || crianca.vinculo === 'pendente' || crianca.vinculo === 'recusado') return { papel: 'aguardando', nivel: null }
  if (perfil === 'responsavel') return { papel: 'responsavel', nivel: null }
  if (perfil === 'profissional_tudo') return { papel: 'profissional', nivel: 'tudo' }
  if (perfil === 'profissional_essencial') return { papel: 'profissional', nivel: 'essencial' }
  if (perfil === 'escola') return { papel: 'escola', nivel: null }
  if (perfil === 'visitante') return { papel: 'visitante', nivel }
  return { papel: 'sem_acesso', nivel: null }
}

/** A criança do endereço (/c/:childId, /aguardando/:childId) e o perfil de quem usa nela. Nula: não está na lista. */
export function useCriancaDaRota(): { childId: string | undefined; crianca: CriancaDaLista | null; perfil: PerfilNaCrianca | null } {
  const { childId } = useParams()
  const { criancas } = useSessao()
  const crianca = childId ? (criancas.find((c) => c.id === childId) ?? null) : null
  return { childId, crianca, perfil: crianca ? perfilNaCrianca(crianca) : null }
}
