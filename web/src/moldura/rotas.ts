// O que cada rota diz à moldura, pelo campo `handle` da tabela de rotas (src/rotas.tsx).
import type { TipoDoTopo } from '../ui/Topo.tsx'
import type { ExigenciaDaRota } from './permissoes.ts'

export interface AlcaDaRota {
  /** O topo da casa da criança nesta rota. */
  topo?: TipoDoTopo
  /** A seção atual: a da navegação e a da doca do telefone. */
  secao?: 'linha' | 'exames' | 'escola'
  /** O que quem usa precisa poder (CriancaDaLista.pode). Quem não pode vai para a casa da criança. */
  exige?: ExigenciaDaRota
  /** Só para conta de família (criar o histórico, aguardar o vínculo). */
  soResponsavel?: boolean
  /** Só para a escola: quem mais puder ler a rota (a família) vai para a casa dele antes de a tela desenhar. */
  soEscola?: boolean
  /** Para onde "Voltar" leva numa tela de tarefa. */
  voltar?: 'linha' | 'escola'
  /**
   * O nome da tela na aba do navegador (textos/sessao.ts, TITULO_DA_ABA). A moldura põe o nome da criança na frente
   * quando quem usa pode ver nomes; a tela pode trocar enquanto está aberta (`useTituloDaAba`).
   */
  titulo?: string
}

export function ehAlcaDaRota(valor: unknown): valor is AlcaDaRota {
  return typeof valor === 'object' && valor !== null
}
