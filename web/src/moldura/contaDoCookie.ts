// Outra aba avisou que alguém entrou. O cookie é um só para todas as abas: se a conta mudou, esta aba não pode seguir
// mostrando (nem mandando pedidos em nome de) a de antes; se é a mesma conta que entrou de novo, nada muda, e o que a
// pessoa digitava aqui continua. Para saber, a aba relê quem é a conta do cookie, como a Sessão: "quem sou eu" (/me)
// quando o back tem, senão a lista de crianças. Nada de identificador passa pelo canal entre as abas.
import { criarCliente, type Cliente } from '../api/cliente.ts'
import type { CriancaDaLista, Eu } from '../api/modelos.ts'

/** Quem é a conta: o id, quando o back diz; senão, a assinatura da lista de crianças (id, perfil, nível e vínculo). */
export interface IdentidadeDaConta {
  id: string | null
  criancas: string
}

type CriancaNaAssinatura = Pick<CriancaDaLista, 'id' | 'perfil' | 'nivel' | 'vinculo'>

function assinatura(criancas: readonly CriancaNaAssinatura[]): string {
  return criancas
    .map((c) => `${c.id}:${c.perfil ?? ''}:${c.nivel ?? ''}:${c.vinculo ?? ''}`)
    .sort()
    .join('|')
}

/** A conta que a aba tem agora, pela Sessão. */
export function identidadeDaSessao(eu: Pick<Eu, 'id'>, criancas: readonly CriancaNaAssinatura[]): IdentidadeDaConta {
  return eu.id !== null ? { id: eu.id, criancas: '' } : { id: null, criancas: assinatura(criancas) }
}

/**
 * A mesma conta? Com o id de um dos lados, vale o id. Sem id dos dois lados (back sem "quem sou eu"), vale a lista de
 * crianças: duas contas com exatamente as mesmas crianças e o mesmo perfil em cada uma passam por uma só.
 */
export function mesmaConta(antes: IdentidadeDaConta, agora: IdentidadeDaConta): boolean {
  if (antes.id !== null || agora.id !== null) return antes.id === agora.id
  return antes.criancas === agora.criancas
}

let cliente: Cliente | null = null

/**
 * Quem é a conta do cookie agora, lida direto do back. Não passa pela memória das consultas: a tela continua com o que
 * tem enquanto a aba decide, e nada aparece pela metade.
 */
export async function lerContaDoCookie(): Promise<IdentidadeDaConta> {
  cliente ??= criarCliente()
  const eu = await cliente.eu()
  if (eu) return { id: eu.userId, criancas: '' }
  const todas: CriancaNaAssinatura[] = []
  let cursor: string | null = null
  do {
    const pagina: Awaited<ReturnType<Cliente['minhasCriancas']>> = await cliente.minhasCriancas(cursor)
    todas.push(...pagina.items.map((c) => ({ id: c.childId, perfil: c.perfil, nivel: c.nivel, vinculo: c.vinculo })))
    cursor = pagina.nextCursor
  } while (cursor !== null)
  return { id: null, criancas: assinatura(todas) }
}
