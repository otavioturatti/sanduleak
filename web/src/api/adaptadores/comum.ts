// O que todo adaptador precisa saber de quem olha: quem é (GET /me), o perfil na criança (GET /me/children) e as
// pessoas da criança (GET /children/{id}/people). GET /me existe desde d4f1cdb; a rota de pessoas ainda é LACUNA: sem
// ela, `pessoas` vem vazia e nenhum nome aparece. Sem /me (back mais velho), `eu.id` vem nulo e ninguém é "você".
import type { Perfil } from '../../../contrato/codigos.ts'
import type { ConferenciaFeita } from '../../../contrato/esquemas.ts'
import { permissao, type Acao } from '../../../contrato/matriz.ts'
import { isoLocal } from '../../dominio/formatar.ts'
import type { Eu, Grupo, OQuePosso, Pessoa, QuemConferiu, QuemEnviou } from '../modelos.ts'

export interface ContextoDoAdaptador {
  eu: Eu
  /** Perfil de quem olha na criança. Nulo quando não se sabe (fora de uma criança, ou lista ainda não carregada). */
  perfil: Perfil | null
  pessoas: readonly Pessoa[]
  /** Os documentos que esta conta enviou por esta aba (src/api/enviadosNestaAba.ts): prova de "enviado por você". */
  enviadosNestaAba?: ReadonlySet<string>
}

export const NINGUEM: Eu = { id: null, nome: null, tipoDeConta: null, verificado: false }

export function contextoVazio(perfil: Perfil | null = null): ContextoDoAdaptador {
  return { eu: NINGUEM, perfil, pessoas: [] }
}

/** A estrela de cada perfil na criança. Visitante e revogado não têm estrela. */
export function grupoDoPerfil(perfil: Perfil | null): Grupo | null {
  if (perfil === 'responsavel') return 'familia'
  if (perfil === 'profissional_tudo' || perfil === 'profissional_essencial') return 'saude'
  if (perfil === 'escola') return 'escola'
  return null
}

export function grupoDaOrigem(origem: string | null | undefined): Grupo | null {
  if (origem === 'familia') return 'familia'
  if (origem === 'profissional') return 'saude'
  if (origem === 'escola') return 'escola'
  return null
}

/** Origem do documento ("escola" não envia documento: vira nulo). */
export function ladoDoDocumento(origem: string | null | undefined): 'familia' | 'profissional' | null {
  return origem === 'familia' || origem === 'profissional' ? origem : null
}

/** A matriz diz "sim" para o perfil, sem depender de quem enviou. */
export function podeSempre(perfil: Perfil | null, acao: Acao): boolean {
  return perfil !== null && permissao(perfil, acao) === 'sim'
}

/** A matriz diz algo além de "não": "sim", "só os próprios" ou "próprio ou liberado". */
export function podeAlgo(perfil: Perfil | null, acao: Acao): boolean {
  return perfil !== null && permissao(perfil, acao) !== 'nao'
}

export function oQuePosso(perfil: Perfil | null): OQuePosso {
  // A escola tem uma tela só (o cartão, os avisos e as observações). A matriz do back dá a ela "só os próprios"
  // em algumas ações de documento, mas no produto ela nunca chega à linha do tempo, aos exames nem ao envio:
  // essas telas falam de laudo e de valor, que a escola não pode nem saber que existem.
  const escola = perfil === 'escola'
  return {
    verLinhaDoTempo: !escola && podeAlgo(perfil, 'ResumoDosRelatorios'),
    verExames: !escola && podeAlgo(perfil, 'CurvasDeExame'),
    enviarDocumento: !escola && podeAlgo(perfil, 'EnviarDocumento'),
    editarSobre: podeAlgo(perfil, 'EditarSobreACrianca'),
    verEscola: podeAlgo(perfil, 'VisaoDaEscola'),
    escreverObservacao: podeAlgo(perfil, 'EscreverObservacao'),
    lerAvisos: podeAlgo(perfil, 'LerAlertas'),
    baixarLinhaDoTempo: podeAlgo(perfil, 'Baixar'),
  }
}

export function pessoaPorId(ctx: ContextoDoAdaptador, id: string | null): Pessoa | null {
  if (id === null) return null
  return ctx.pessoas.find((p) => p.id === id) ?? null
}

export function ehVoce(ctx: ContextoDoAdaptador, id: string | null): boolean {
  return id !== null && ctx.eu.id !== null && id === ctx.eu.id
}

/**
 * Quem olha enviou o documento? Verdadeiro ou falso só quando se sabe: pelo back (`enviadoPorVoce`), pela lista dos
 * enviados por esta aba, ou pelo autor comparado com "quem sou eu". Nulo: não se sabe (back sem /me, autor escondido
 * no laudo aguardando).
 */
export function enviadoPorQuemOlha(
  ctx: ContextoDoAdaptador,
  documentId: string,
  autor: string | null | undefined,
  doBack: boolean | undefined,
): boolean | null {
  if (doBack !== undefined) return doBack
  if (ctx.enviadosNestaAba?.has(documentId) === true) return true
  if (autor === null || autor === undefined || ctx.eu.id === null) return null
  return autor === ctx.eu.id
}

/**
 * Quem enviou. `enviadoPorVoce` é o campo LACUNA; sem ele, "é você" sai da comparação com o id de "quem sou eu"
 * (no back de hoje, nunca). O nome vem da lista de pessoas; o grupo, da origem do documento.
 */
export function quemEnviou(
  ctx: ContextoDoAdaptador,
  autor: string | null,
  origem: string | null | undefined,
  enviadoPorVoce: boolean | undefined,
  verificadoDoBack: boolean,
): QuemEnviou {
  const voce = enviadoPorVoce ?? ehVoce(ctx, autor)
  const id = autor ?? (voce ? ctx.eu.id : null)
  const pessoa = pessoaPorId(ctx, id)
  return {
    id,
    nome: pessoa?.nome ?? (voce ? ctx.eu.nome : null),
    ehVoce: voce,
    verificado: verificadoDoBack || (pessoa?.verificado ?? false) || (voce && ctx.eu.verificado),
    grupo: grupoDaOrigem(origem) ?? pessoa?.grupo ?? null,
  }
}

export function quemConferiu(ctx: ContextoDoAdaptador, conferencias: readonly ConferenciaFeita[] | undefined): QuemConferiu[] {
  return (conferencias ?? []).map((c) => {
    const pessoa = pessoaPorId(ctx, c.userId)
    const voce = ehVoce(ctx, c.userId)
    return {
      id: c.userId,
      nome: pessoa?.nome ?? (voce ? ctx.eu.nome : null),
      grupo: c.origem === 'familia' ? 'familia' : 'saude',
      ehVoce: voce,
      verificado: (pessoa?.verificado ?? false) || (voce && ctx.eu.verificado),
      em: c.em,
    }
  })
}

/**
 * Laudo da família sem conferência de profissional. Só se afirma com a lista de conferências (LACUNA): sem ela o back
 * não disse quem conferiu, e a resposta é nula (a tela não afirma nada, nem que um profissional conferiu, nem que não).
 * Laudo de profissional: falso, porque não se aplica. Origem desconhecida: nula.
 */
export function semConferenciaDoMedico(
  origem: 'familia' | 'profissional' | null,
  conferencias: readonly ConferenciaFeita[] | undefined,
): boolean | null {
  if (origem === 'profissional') return false
  if (origem === null || conferencias === undefined) return null
  return !conferencias.some((c) => c.origem === 'profissional')
}

/**
 * A página do laudo, quando o back não diz `podeAbrir` (PaginaDoDocumento.cs:61-72): a família vê tudo; quem enviou e
 * quem pode conferir veem; o nível tudo ("próprio ou liberado") vê o laudo da família e o que a família liberou (D23,
 * que não chega ao front). Sem saber, não se conclui "não": a tela pede a página e o 404 vira "sem papel". "Não" só
 * quando a matriz proíbe o perfil (a escola), ou quando ela dá "só os próprios" e se sabe que o laudo não é de quem olha.
 */
export function paginaServida(
  perfil: Perfil | null,
  enviadoPorVoce: boolean | null,
  podeConferir: boolean,
): boolean {
  if (perfil === null) return true
  const regra = permissao(perfil, 'CopiaLimpa')
  if (regra === 'nao') return false
  if (regra === 'so_proprios') return enviadoPorVoce !== false || podeConferir
  return true
}

/**
 * O `podeAbrir` do back da dev diz "não" ao nível tudo no laudo da família, embora a rota da página o sirva
 * (PaginaDoDocumento.cs:63-64, `familyDocument`). Só esse "não" do back é corrigido.
 */
export function laudoDaFamiliaAbreParaONivelTudo(perfil: Perfil | null, origem: 'familia' | 'profissional' | null): boolean {
  return perfil !== null && permissao(perfil, 'CopiaLimpa') === 'proprio_ou_liberado' && origem === 'familia'
}

/** O dia (AAAA-MM-DD, no fuso do aparelho) de um instante. */
export function diaDoInstante(instante: string): string {
  return isoLocal(new Date(instante))
}
