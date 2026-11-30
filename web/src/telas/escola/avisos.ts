// A ordem dos avisos na tela da escola (maquetes/50-escola.html, aviso-c e ciente-c): o aviso sem ciente vem antes
// do cartão, com o único ponto aceso; os que já têm ciente vêm depois do cartão. O aviso marcado agora não pula de
// lugar: fica no alto até a próxima abertura, mesmo depois que o back passa a mandá-lo como lido.
import type { Aviso } from '../../api/modelos.ts'

export const DE_QUEM: Record<Aviso['origem'], string> = {
  familia: 'Aviso da família',
  profissional: 'Aviso de profissional',
  escola: 'Aviso da escola',
}

/**
 * Os avisos que receberam "Marcar ciente" nesta abertura da tela: o id e a hora do clique que deu certo
 * (nula enquanto o pedido anda). Eles ficam presos no lugar em que estavam.
 */
export type CientesDestaAbertura = ReadonlyMap<string, string | null>

export interface AvisosDaTela {
  /** Antes do cartão: os sem ciente e os marcados nesta abertura, do mais novo ao mais antigo. */
  noAlto: Aviso[]
  /** Depois do cartão: os que já tinham ciente, do mais novo ao mais antigo. */
  vistos: Aviso[]
  /** O aviso que pede "Marcar ciente" agora (o ponto aceso e o botão principal). Nulo: nenhum. */
  daVez: string | null
}

function maisNovoPrimeiro(a: Aviso, b: Aviso): number {
  return Date.parse(b.criadoEm) - Date.parse(a.criadoEm)
}

/** Ainda pede "Marcar ciente": sem ciente no back e sem um clique que já deu certo. */
export function pedeCiente(aviso: Aviso, nestaAbertura: CientesDestaAbertura): boolean {
  return aviso.podeMarcarCiente && !nestaAbertura.get(aviso.id)
}

export function separarAvisos(avisos: readonly Aviso[], nestaAbertura: CientesDestaAbertura): AvisosDaTela {
  const ficaNoAlto = (a: Aviso) => a.podeMarcarCiente || nestaAbertura.has(a.id)
  const noAlto = avisos.filter(ficaNoAlto).sort(maisNovoPrimeiro)
  const vistos = avisos.filter((a) => !ficaNoAlto(a)).sort(maisNovoPrimeiro)
  const daVez = noAlto.find((a) => pedeCiente(a, nestaAbertura))?.id ?? null
  return { noAlto, vistos, daVez }
}

/**
 * A hora do ciente desta conta: a que o back mandou ou, logo depois do clique, a do próprio clique. Nula: sem ciente,
 * ou o back de hoje, que não manda a hora na rota da escola.
 */
export function horaDoCiente(aviso: Aviso, nestaAbertura: CientesDestaAbertura): string | null {
  return aviso.cienteEm ?? nestaAbertura.get(aviso.id) ?? null
}

/** O aviso já tem o ciente desta conta. Aviso que a própria escola escreveu é lido sem ciente: não diz que marcou. */
export function temCiente(aviso: Aviso, nestaAbertura: CientesDestaAbertura): boolean {
  if (horaDoCiente(aviso, nestaAbertura) !== null) return true
  return !pedeCiente(aviso, nestaAbertura) && aviso.lido && aviso.origem !== 'escola'
}
