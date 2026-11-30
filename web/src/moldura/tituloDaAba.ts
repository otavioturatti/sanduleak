// O título da aba do navegador nas telas da casa da criança (maquetes: a médica com duas crianças abertas em duas
// abas precisa saber qual é qual; o leitor de tela anuncia o título ao trocar de página).
import { NOME_DO_PRODUTO } from '../config.ts'
import type { PerfilNaCrianca } from './Sessao.tsx'

/**
 * Quem vê o nome da criança no título: a família e a saúde nível tudo, os mesmos que veem nomes na constelação. A
 * escola e o nível essencial, não: o computador pode ser de uso comum, e o histórico do navegador guarda o título.
 */
export function tituloComNome(perfil: PerfilNaCrianca | null): boolean {
  return perfil?.papel === 'responsavel' || (perfil?.papel === 'profissional' && perfil.nivel === 'tudo')
}

/** "Benício: Linha do tempo | Sanduleak", ou "Página da escola | Sanduleak" sem o nome. Sem tela: só o produto. */
export function tituloDaAba(tela: string | undefined, primeiroNome: string | null): string {
  if (!tela) return NOME_DO_PRODUTO
  return primeiroNome ? `${primeiroNome}: ${tela} | ${NOME_DO_PRODUTO}` : `${tela} | ${NOME_DO_PRODUTO}`
}
