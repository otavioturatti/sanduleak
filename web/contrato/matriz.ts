// A matriz de permissões do back (Access/Policy/PermissionMatrix.cs), num lugar só para o servidor falso (duplo/acesso.ts)
// e para o front, que decide pelo perfil o que mostrar e nunca chama a rota que vai negar: cada pedido negado também
// vira um evento "negado" no registro de acessos que a família vê.
import type { Perfil } from './codigos.ts'

/** As ações da matriz (ChildAction). */
export type Acao =
  | 'ResumoECartao'
  | 'CurvasDeExame'
  | 'ResumoDosRelatorios'
  | 'CopiaLimpa'
  | 'EnviarDocumento'
  | 'ConfirmarLeitura'
  | 'EscreverAlerta'
  | 'LerAlertas'
  | 'ConcederERevogar'
  | 'Baixar'
  | 'RegistroDeAcessos'
  | 'VisaoDaEscola'
  | 'EscreverObservacao'
  | 'EditarSobreACrianca'
  | 'DescartarDocumento'

/** Sim; não; só o que a pessoa enviou; ou o que enviou mais o que a família liberou. */
export type Permissao = 'nao' | 'sim' | 'so_proprios' | 'proprio_ou_liberado'

const N: Permissao = 'nao'
const S: Permissao = 'sim'
const P: Permissao = 'so_proprios'
const L: Permissao = 'proprio_ou_liberado'

/** Colunas na ordem do back: responsável, profissional tudo, profissional essencial, escola, visitante, revogado. */
export const PERFIS_DA_MATRIZ = [
  'responsavel',
  'profissional_tudo',
  'profissional_essencial',
  'escola',
  'visitante',
  'revogado',
] as const satisfies readonly Perfil[]

export const MATRIZ: Readonly<Record<Acao, readonly Permissao[]>> = {
  ResumoECartao: [S, S, S, S, S, N],
  CurvasDeExame: [S, S, N, N, S, N],
  ResumoDosRelatorios: [S, S, P, P, P, P],
  CopiaLimpa: [S, L, P, N, P, P],
  EnviarDocumento: [S, S, S, N, S, N],
  ConfirmarLeitura: [P, P, P, N, P, P],
  EscreverAlerta: [S, S, S, S, N, N],
  LerAlertas: [S, P, P, P, S, N],
  ConcederERevogar: [S, N, N, N, N, N],
  Baixar: [S, P, P, N, N, P],
  RegistroDeAcessos: [S, P, P, P, N, N],
  VisaoDaEscola: [S, N, N, S, N, N],
  EscreverObservacao: [N, N, N, S, N, N],
  EditarSobreACrianca: [S, N, N, N, N, N],
  // Desde d4f1cdb: a família descarta qualquer documento ainda não confirmado (até o enviado por outra pessoa, por
  // engano); os outros, só o que enviaram; a escola, nada (PermissionMatrix.cs:34-35).
  DescartarDocumento: [S, P, P, N, P, P],
}

export function permissao(perfil: Perfil, acao: Acao): Permissao {
  return MATRIZ[acao][PERFIS_DA_MATRIZ.indexOf(perfil)] ?? N
}
