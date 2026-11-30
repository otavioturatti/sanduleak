// Quem usa, as crianças da lista e as pessoas da criança.
import type * as e from '../../../contrato/esquemas.ts'
import type { CriancaDaLista, EstadoDaEstrela, Eu, Grupo, Pessoa, PessoasDaCrianca } from '../modelos.ts'
import { NINGUEM, grupoDoPerfil, oQuePosso } from './comum.ts'

/** GET /me. Nulo: a rota não existe (back de hoje). */
export function adaptarEu(bruto: e.Eu | null): Eu {
  if (bruto === null) return NINGUEM
  return { id: bruto.userId, nome: bruto.nome, tipoDeConta: bruto.tipoDeConta, verificado: bruto.verificado }
}

export function adaptarCrianca(bruto: e.Crianca): CriancaDaLista {
  return {
    id: bruto.childId,
    nome: bruto.nome,
    perfil: bruto.perfil,
    nivel: bruto.nivel,
    vinculo: bruto.vinculo,
    nascimento: bruto.dataNascimento ?? null,
    laudosAConferir: bruto.laudosAConferir ?? null,
    meuGrupo: grupoDoPerfil(bruto.perfil),
    pode: oQuePosso(bruto.perfil),
  }
}

/**
 * A lista "Escolha a criança": quem tem laudo esperando vem primeiro (mais laudos antes), o resto em ordem alfabética.
 * O back manda pela data de criação do histórico; a ordem é da tela (maquete 60-entrar, criancas-fio-c).
 */
export function adaptarCriancas(brutas: readonly e.Crianca[]): CriancaDaLista[] {
  return brutas.map(adaptarCrianca).sort((a, b) => {
    const pa = a.laudosAConferir ?? 0
    const pb = b.laudosAConferir ?? 0
    if (pa !== pb) return pb - pa
    return a.nome.localeCompare(b.nome, 'pt-BR')
  })
}

function grupoDoPapel(papel: e.Pessoa['papel']): Grupo | null {
  if (papel === 'responsavel') return 'familia'
  if (papel === 'profissional') return 'saude'
  if (papel === 'escola') return 'escola'
  return null
}

const GRUPOS: readonly Grupo[] = ['familia', 'saude', 'escola']

/**
 * GET /children/{id}/people. Nulo: a rota não existe (back de hoje); aí só se sabe a estrela de quem usa, e a da
 * família fica presente, porque todo histórico aprovado tem um responsável.
 */
export function adaptarPessoas(bruto: e.Pessoas | null, meuGrupo: Grupo | null): PessoasDaCrianca {
  if (bruto === null) {
    const estrelas = Object.fromEntries(
      GRUPOS.map((g): [Grupo, EstadoDaEstrela] => [g, g === meuGrupo ? 'acesa' : g === 'familia' ? 'presente' : 'apagada']),
    ) as Record<Grupo, EstadoDaEstrela>
    return { conhecidas: false, pessoas: [], estrelas }
  }
  const pessoas: Pessoa[] = bruto.items.map((p) => ({
    id: p.userId,
    nome: p.nome,
    grupo: grupoDoPapel(p.papel),
    papel: p.papel,
    nivel: p.nivel,
    conselho: p.conselho,
    verificado: p.verificado,
    ativo: p.ativo,
    ehVoce: p.eu,
  }))
  const minha = pessoas.find((p) => p.ehVoce)?.grupo ?? meuGrupo
  const estrelas = Object.fromEntries(
    GRUPOS.map((g): [Grupo, EstadoDaEstrela] => {
      if (g === minha) return [g, 'acesa']
      return [g, pessoas.some((p) => p.ativo && p.grupo === g) ? 'presente' : 'apagada']
    }),
  ) as Record<Grupo, EstadoDaEstrela>
  return { conhecidas: true, pessoas, estrelas }
}
