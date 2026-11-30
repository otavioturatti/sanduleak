// O texto embaixo de cada estrela da constelação: quem cuida da criança em cada grupo ("Você e Taíssa").
// Só nome de verdade entra: quem não tem nome para quem olha não vira "Alguém" nem "Responsável"; o grupo fica só
// com o nome dele. A escola e o nível essencial não veem ninguém: só "Você" na estrela acesa.
import type { Grupo, PessoasDaCrianca } from '../api/modelos.ts'
import { ESTRELA } from '../textos/comuns.ts'

const TITULO = /^(dra?|prof|profa)\.?$/i
const GRUPOS: readonly Grupo[] = ['familia', 'saude', 'escola']

/** "Dra. Iolanda Ferraz Quintal" vira "Dra. Iolanda": o tratamento fica, o sobrenome sai. */
export function nomeCurto(nome: string): string {
  const partes = nome.trim().split(/\s+/)
  const [primeira, segunda] = partes
  if (!primeira) return nome
  if (TITULO.test(primeira) && segunda) return `${primeira} ${segunda}`
  return primeira
}

function juntar(nomes: string[]): string {
  if (nomes.length <= 1) return nomes[0] ?? ''
  if (nomes.length === 2) return `${nomes[0]} e ${nomes[1]}`
  return `${nomes[0]}, ${nomes[1]} e mais ${nomes.length - 2}`
}

/**
 * Embaixo de cada estrela. `comNomes` falso (escola e nível essencial): só "Você" na estrela acesa. Com nomes
 * (família e saúde nível tudo): quem do grupo tem nome, com "Você" primeiro; "Ninguém ainda" na estrela apagada.
 * Grupo sem texto fica de fora: a constelação mostra só o nome do grupo.
 */
export function quemCuida(pessoas: PessoasDaCrianca, comNomes = true): Partial<Record<Grupo, string>> {
  const resultado: Partial<Record<Grupo, string>> = {}
  for (const grupo of GRUPOS) {
    const estado = pessoas.estrelas[grupo]
    if (!comNomes) {
      if (estado === 'acesa') resultado[grupo] = ESTRELA.voce
      continue
    }
    const doGrupo = pessoas.pessoas.filter((p) => p.grupo === grupo && p.ativo)
    const nomes = [...doGrupo]
      .sort((a, b) => Number(b.ehVoce) - Number(a.ehVoce))
      .flatMap((p) => {
        if (p.ehVoce) return [ESTRELA.voce]
        if (!p.nome) return []
        return [grupo === 'escola' ? p.nome : nomeCurto(p.nome)]
      })
    if (nomes.length === 0 && estado === 'acesa') nomes.push(ESTRELA.voce)
    if (nomes.length > 0) resultado[grupo] = juntar(nomes)
    else if (estado === 'apagada') resultado[grupo] = ESTRELA.apagada
  }
  return resultado
}
