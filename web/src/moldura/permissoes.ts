// Quem pode ver cada rota da criança e para onde vai quem não pode. A matriz vem do back (CriancaDaLista.pode);
// aqui só se decide o caminho. Nunca se diz "sem permissão": quem não pode é levado para a tela certa.
import type { TipoDeConta } from '../../contrato/codigos.ts'
import type { CriancaDaLista, Eu, OQuePosso } from '../api/modelos.ts'
import type { AlcaDaRota } from './rotas.ts'

export type ExigenciaDaRota = keyof OQuePosso

/**
 * A conta é de família? Com o tipo da conta (back corrigido), é o tipo que diz. Sem ele (back de hoje, sem "quem sou
 * eu"), as crianças dizem: conta de família tem um histórico que criou ou que espera o time; conta que só acompanha
 * crianças como saúde, escola ou visita não é. Sem criança nenhuma, a tela não tem como saber, e a primeira entrada
 * sem convite é de família (telas/criancas/regras.ts, comecoDaConta).
 */
export function ehContaDeFamilia(tipoDeConta: TipoDeConta | null, criancas: readonly CriancaDaLista[]): boolean {
  if (tipoDeConta !== null) return tipoDeConta === 'responsavel'
  if (criancas.length === 0) return true
  return criancas.some((c) => c.perfil === 'responsavel' || c.vinculo !== null || c.perfil === null)
}

/** A conta é de escola (ou de instrutor, que cai no mesmo perfil)? Sem o tipo, vale a criança acompanhada como escola. */
export function ehContaDeEscola(eu: Pick<Eu, 'tipoDeConta'>, criancas: readonly CriancaDaLista[]): boolean {
  if (eu.tipoDeConta !== null) return eu.tipoDeConta === 'escola' || eu.tipoDeConta === 'instrutor'
  return criancas.some((c) => c.perfil === 'escola')
}

/**
 * A casa da criança para quem usa: a linha do tempo; para a escola, a tela da escola; com o vínculo esperando o
 * time ou recusado, a tela do aguardando (só para a família, que é quem cria o histórico). Nulo: nenhuma tela desta
 * criança é para esta conta, e ela sai da lista.
 */
export function casaDaCrianca(crianca: CriancaDaLista, contaDeFamilia = true): string | null {
  const esperando = crianca.vinculo === 'pendente' || crianca.vinculo === 'recusado' || crianca.perfil === null
  if (esperando) return contaDeFamilia ? `/aguardando/${crianca.id}` : null
  if (crianca.perfil === 'revogado') return null
  if (crianca.pode.verLinhaDoTempo) return `/c/${crianca.id}`
  if (crianca.perfil === 'escola' && crianca.pode.verEscola) return `/c/${crianca.id}/escola`
  return null
}

/**
 * Para onde levar quem abriu uma rota da criança. Nulo: pode ficar. `nao_encontrado`: a tela diz "não encontramos",
 * como para uma criança que não está na lista.
 * Sem casa nenhuma, volta para a lista de crianças (que não leva de novo a esta criança). A escola que digita o
 * endereço de uma tela de saúde (a linha do tempo, Exames, um laudo, o envio, um registro) não é levada para a casa
 * dela: ela não pode nem saber que essas telas existem, e a resposta é a mesma de um endereço que não existe.
 */
export function desvioDaRota(
  crianca: CriancaDaLista,
  exige: ExigenciaDaRota | undefined,
  contaDeFamilia = true,
): string | 'nao_encontrado' | null {
  const casa = casaDaCrianca(crianca, contaDeFamilia)
  if (casa === null) return '/criancas'
  if (casa.startsWith('/aguardando/')) return casa
  if (exige && !crianca.pode[exige]) return crianca.perfil === 'escola' ? 'nao_encontrado' : casa
  return null
}

export type DecisaoDaRota = { tipo: 'ficar' } | { tipo: 'ir'; para: string } | { tipo: 'nao_encontrado' }

export interface PedidoDaRota {
  /** O caminho aberto agora (sem a busca). */
  caminho: string
  alca: AlcaDaRota
  contaDeFamilia: boolean
  /** A criança do endereço; `childId` sem criança quer dizer que ela não está na lista. */
  childId: string | undefined
  crianca: CriancaDaLista | null
}

function semBarraNoFim(caminho: string): string {
  return caminho.length > 1 ? caminho.replace(/\/+$/, '') : caminho
}

/**
 * A decisão da Guarda, antes de desenhar qualquer coisa da rota. Nunca leva para o próprio caminho: se a tela certa
 * for a mesma que está aberta e ela não pode ficar, a resposta é "não encontramos" (sem laço de redirecionamento).
 */
export function decidirRota({ caminho, alca, contaDeFamilia, childId, crianca }: PedidoDaRota): DecisaoDaRota {
  const ir = (para: string): DecisaoDaRota =>
    semBarraNoFim(para) === semBarraNoFim(caminho) ? { tipo: 'nao_encontrado' } : { tipo: 'ir', para }

  if (alca.soResponsavel && !contaDeFamilia) return ir('/criancas')
  if (childId === undefined) return { tipo: 'ficar' }
  // Criança que não está na lista: "não encontramos", sem dizer se ela existe.
  if (!crianca) return { tipo: 'nao_encontrado' }
  const desvio = desvioDaRota(crianca, alca.exige, contaDeFamilia)
  if (desvio === 'nao_encontrado') return { tipo: 'nao_encontrado' }
  if (desvio && !alca.soResponsavel) return ir(desvio)
  // A tela da escola é só da escola. A família também lê a rota (as observações), mas a casa dela é a linha do tempo.
  if (alca.soEscola && crianca.perfil !== 'escola') return ir(casaDaCrianca(crianca, contaDeFamilia) ?? '/criancas')
  return { tipo: 'ficar' }
}
