// Quem pode o quê numa criança. Cópia da matriz do back (Access/Policy/PermissionMatrix.cs), da regra do perfil
// (Access/Contracts/AccessContracts.cs, AccessProfiles.From) e das políticas de linha do banco (RLS) que as rotas
// do front atravessam (migrações Documentos, Resultados, LinhaDoTempo, Alertas, VisaoDaEscola).
// A matriz mora em contrato/matriz.ts, para o front usar a mesma.
import type { Perfil } from '../contrato/codigos.ts'
import { MATRIZ, PERFIS_DA_MATRIZ, permissao, type Acao, type Permissao } from '../contrato/matriz.ts'
import type { Concessao, Documento, Estado, Usuario } from './tipos.ts'

export { MATRIZ, PERFIS_DA_MATRIZ, permissao, type Acao, type Permissao }

const N: Permissao = 'nao'

export interface DecisaoDeAcesso {
  perfil: Perfil | null
  permissao: Permissao
}

export const NEGADO: DecisaoDeAcesso = { perfil: null, permissao: N }

export function usuarioPorId(estado: Estado, id: string): Usuario | null {
  return estado.usuarios.find((usuario) => usuario.id === id) ?? null
}

export function responsavelAprovado(estado: Estado, usuarioId: string, criancaId: string): boolean {
  return estado.responsaveis.some(
    (r) => r.criancaId === criancaId && r.usuarioId === usuarioId && r.removidoEm === null && r.prova === 'aprovado',
  )
}

function ativa(concessao: Concessao, agora: number): boolean {
  return concessao.revogadaEm === null && (concessao.venceEm === null || concessao.venceEm > agora)
}

/** A concessão ativa mais recente da pessoa na criança. */
export function concessaoAtiva(estado: Estado, usuarioId: string, criancaId: string, agora: number): Concessao | null {
  let achada: Concessao | null = null
  for (const c of estado.concessoes) {
    if (c.criancaId !== criancaId || c.usuarioId !== usuarioId || !ativa(c, agora)) continue
    if (achada === null || c.concedidaEm > achada.concedidaEm) achada = c
  }
  return achada
}

/** AccessProfiles.From: a regra do perfil num lugar só. */
export function perfilDe(
  responsavelOk: boolean,
  tipoDaConta: string | null,
  nivelAtivo: string | null,
  tipoDaConcessao: string | null,
  algumaConcessao: boolean,
): Perfil | null {
  if (responsavelOk) return 'responsavel'
  if (nivelAtivo !== null) {
    if (tipoDaConta === 'escola' || tipoDaConta === 'instrutor') return 'escola'
    if (tipoDaConta === 'visitante' || tipoDaConcessao === 'visita') return 'visitante'
    return nivelAtivo === 'tudo' ? 'profissional_tudo' : 'profissional_essencial'
  }
  return algumaConcessao ? 'revogado' : null
}

/** AccessPolicy.ProfileAsync: o perfil resolvido a cada pedido (revogação vale na hora). */
export function perfilNaCrianca(estado: Estado, usuarioId: string, criancaId: string, agora: number): Perfil | null {
  const concessao = concessaoAtiva(estado, usuarioId, criancaId, agora)
  return perfilDe(
    responsavelAprovado(estado, usuarioId, criancaId),
    usuarioPorId(estado, usuarioId)?.tipo ?? null,
    concessao?.nivel ?? null,
    concessao?.tipo ?? null,
    estado.concessoes.some((c) => c.criancaId === criancaId && c.usuarioId === usuarioId),
  )
}

export function decidirAcesso(
  estado: Estado,
  usuarioId: string,
  criancaId: string,
  acao: Acao,
  agora: number,
): DecisaoDeAcesso {
  const perfil = perfilNaCrianca(estado, usuarioId, criancaId, agora)
  return perfil === null ? NEGADO : { perfil, permissao: permissao(perfil, acao) }
}

/** access.level_of: 'guardian', o nível da concessão ativa, ou nulo. */
export function nivelNaCrianca(estado: Estado, usuarioId: string, criancaId: string, agora: number): string | null {
  if (responsavelAprovado(estado, usuarioId, criancaId)) return 'guardian'
  return concessaoAtiva(estado, usuarioId, criancaId, agora)?.nivel ?? null
}

/** access.is_school */
export function ehEscola(estado: Estado, usuarioId: string): boolean {
  const tipo = usuarioPorId(estado, usuarioId)?.tipo
  return tipo === 'escola' || tipo === 'instrutor'
}

/** access.is_visitor */
export function ehVisitante(estado: Estado, usuarioId: string, criancaId: string, agora: number): boolean {
  return estado.concessoes.some(
    (c) => c.criancaId === criancaId && c.usuarioId === usuarioId && c.tipo === 'visita' && ativa(c, agora),
  )
}

/** access.people_of: responsáveis aprovados mais quem tem concessão ativa. */
export function pessoasDaCrianca(estado: Estado, criancaId: string, agora: number): string[] {
  const ids = new Set<string>()
  for (const r of estado.responsaveis) {
    if (r.criancaId === criancaId && r.prova === 'aprovado' && r.removidoEm === null) ids.add(r.usuarioId)
  }
  for (const c of estado.concessoes) if (c.criancaId === criancaId && ativa(c, agora)) ids.add(c.usuarioId)
  return [...ids]
}

/** Selo válido do time (identity.verifications com valid_until no futuro). */
export function temSelo(estado: Estado, usuarioId: string, agora: number): boolean {
  const selo = usuarioPorId(estado, usuarioId)?.selo
  return selo !== null && selo !== undefined && selo.validoAte > agora
}

// ------------------------------------------------------------------------------------------------
// Políticas de linha (RLS) que as rotas do front atravessam.
// ------------------------------------------------------------------------------------------------

/** documents_read: família e nível tudo (fora escola) veem tudo; os outros, só o que enviaram. */
export function documentoVisivel(estado: Estado, usuarioId: string, documento: Documento, agora: number): boolean {
  const nivel = nivelNaCrianca(estado, usuarioId, documento.criancaId, agora)
  return ((nivel === 'guardian' || nivel === 'tudo') && !ehEscola(estado, usuarioId)) || documento.enviadoPor === usuarioId
}

/** results_read: família e nível tudo (fora escola), ou resultado de documento que a pessoa enviou. */
export function resultadoVisivel(
  estado: Estado,
  usuarioId: string,
  criancaId: string,
  documentoId: string,
  agora: number,
): boolean {
  const nivel = nivelNaCrianca(estado, usuarioId, criancaId, agora)
  if ((nivel === 'guardian' || nivel === 'tudo') && !ehEscola(estado, usuarioId)) return true
  return estado.documentos.some((d) => d.id === documentoId && d.enviadoPor === usuarioId)
}

/** entries_read: família; nível tudo fora escola e fora visita; ou o próprio autor. */
export function entradaVisivel(estado: Estado, usuarioId: string, criancaId: string, autor: string, agora: number): boolean {
  const nivel = nivelNaCrianca(estado, usuarioId, criancaId, agora)
  if (nivel === 'guardian') return true
  const visita = estado.concessoes.some(
    (c) => c.criancaId === criancaId && c.usuarioId === usuarioId && c.tipo === 'visita' && c.revogadaEm === null,
  )
  if (nivel === 'tudo' && !ehEscola(estado, usuarioId) && !visita) return true
  return autor === usuarioId
}

/**
 * Permissão "só os próprios" ou "próprio ou liberado" aplicada a um documento. O duplo não tem a liberação da família;
 * com as lacunas, `liberado` conta o laudo da família como liberado ao profissional nível tudo que o confere
 * (pedido de 28/11/2026: a médica que confere o laudo da família vê a página).
 */
export function permiteDocumento(perm: Permissao, documento: Documento, usuarioId: string, liberado = false): boolean {
  if (perm === 'sim') return true
  if (perm === 'nao') return false
  if (perm === 'proprio_ou_liberado' && liberado) return true
  return documento.enviadoPor === usuarioId
}
