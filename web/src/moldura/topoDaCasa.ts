// O que a tela diz ao topo da casa da criança, e onde fica o fio da tela.
// A tela chama `useAjustarTopo` com dados simples (nada de componente): a moldura monta o topo com eles.
import { createContext, useContext, useLayoutEffect, useState } from 'react'
import { useLocation } from 'react-router'
import type { Grupo } from '../api/modelos.ts'
import { useArranjo } from '../estilo/arranjo.ts'
import type { TipoDoTopo } from '../ui/Topo.tsx'
import type { EntradaDaTela } from './entradaDaTela.ts'

export interface AjustesDoTopo {
  /** Tarefa e seção: a linha de contexto ("Laudo de exames, Laboratório Quelvara, coleta em 19/03/2024"). */
  apoio?: string
  /** Tarefa, só no computador: mais uma linha ("2 páginas, 23 valores lidos"). */
  apoio2?: string
  /**
   * Topo grande encolhido: o que espera quem olha, com link ("2 laudos esperam você conferir"). `textoCurto` vai no
   * telefone, onde o aviso divide a linha com "Conta" ("2 laudos esperam você").
   */
  aviso?: { texto: string; textoCurto?: string; para: string }
  /**
   * "Enviar documento" no topo grande e na doca. Um botão principal por tela: ele é o principal só quando nada
   * espera conferência; havendo, a tela diz `contorno` e o principal é o do registro ("Conferir 2 valores"). Quando
   * a própria tela já tem o envio como principal ("Enviar o primeiro documento"), ela diz `oculto` e ele some.
   * Padrão: principal.
   */
  enviar?: 'principal' | 'contorno' | 'oculto'
  /** Topo grande, computador: a frase à esquerda da constelação quando ela filtra a lista. */
  dica?: string
  /** Tarefa: para onde "Voltar" leva, quando não é a linha do tempo, e o texto do botão do computador. */
  voltar?: { para: string; texto?: string }
  /** A ação da doca do telefone na tela da escola ("Nova observação"). */
  acaoDaDoca?: { texto: string; para: string }
  /** A constelação vira filtro da lista (linha do tempo). O grupo escolhido sai de `useFiltroDaConstelacao`. */
  constelacaoFiltra?: boolean
  /** No computador, a vertical do fio da tela, quando difere do padrão do topo (tarefa: 736; seção: 72). */
  xDoFio?: number
  /** No computador, quanto o conteúdo de cada item começa à direita do fio, quando difere do padrão do topo. */
  recuoDoFio?: number
  /**
   * No computador, a tela ocupa exatamente a altura da janela e rola por dentro (o papel e a coluna, cada um no seu
   * lugar): a moldura tira o respiro do pé da página, para a página da janela não rolar.
   */
  naJanela?: boolean
}

export interface ContextoDoTopo {
  definir: (caminho: string, ajustes: AjustesDoTopo) => void
  /** O nome da tela na aba do navegador, quando a tela troca o da rota (vale só no caminho dela). */
  definirTitulo: (caminho: string, titulo: string | undefined) => void
  /** Primeira abertura desta tela na sessão (a entrada inteira) ou volta a ela (direta). */
  entrada: EntradaDaTela
  tipo: TipoDoTopo
  /** A vertical do fio no computador, já com o ajuste da tela. */
  xDoFio: number
  /** Onde o conteúdo começa, à direita do fio, no computador, já com o ajuste da tela. */
  recuoDoFio: number
  filtro: Grupo | null
  setFiltro: (grupo: Grupo | null) => void
}

export const ContextoDaCasa = createContext<ContextoDoTopo | null>(null)

/**
 * A tela ajusta o topo da casa da criança. Os ajustes valem enquanto a tela está aberta (somem ao trocar de rota).
 * Use dados simples: o efeito compara pelo conteúdo, para não redesenhar o topo a cada passada.
 */
export function useAjustarTopo(ajustes: AjustesDoTopo): void {
  const casa = useContext(ContextoDaCasa)
  const { pathname } = useLocation()
  const chave = JSON.stringify(ajustes)
  useLayoutEffect(() => {
    casa?.definir(pathname, JSON.parse(chave) as AjustesDoTopo)
  }, [casa, pathname, chave])
}

/**
 * A tela troca o nome dela na aba do navegador enquanto está aberta, depois do título da rota (a conferência do laudo
 * chama com `TITULO_DA_ABA.conferirLaudo`: "Benício: Conferir laudo"). Passe só o nome da tela: a moldura põe o nome
 * da criança na frente quando quem usa pode ver nomes, e nunca na escola nem no nível essencial. Quando a parte da
 * tela que chamou sai (a conferência que vira "Laudo conferido" no mesmo endereço), volta o `titulo` da rota
 * (src/rotas.tsx). Nunca nome de exame nem valor.
 */
export function useTituloDaAba(titulo: string | undefined): void {
  const casa = useContext(ContextoDaCasa)
  const { pathname } = useLocation()
  useLayoutEffect(() => {
    casa?.definirTitulo(pathname, titulo)
    return () => casa?.definirTitulo(pathname, undefined)
  }, [casa, pathname, titulo])
}

/**
 * "inteira" na primeira abertura desta tela da criança na sessão; "direta" nas voltas a ela. A mesma informação está
 * no elemento raiz da casa, em `data-entrada`, para as peças lerem pelo CSS (`[data-entrada='direta'] ...`).
 */
export function useEntradaDaTela(): EntradaDaTela {
  return useContext(ContextoDaCasa)?.entrada ?? 'inteira'
}

/** O grupo escolhido na constelação (filtro da linha do tempo). Nulo: todos. */
export function useFiltroDaConstelacao(): [Grupo | null, (grupo: Grupo | null) => void] {
  const casa = useContext(ContextoDaCasa)
  return [casa?.filtro ?? null, casa?.setFiltro ?? (() => undefined)]
}

/** A vertical do fio padrão de cada topo, no computador (no telefone é sempre 28). */
export const X_DO_FIO: Record<TipoDoTopo, number> = { grande: 168, secao: 72, tarefa: 736 }

/**
 * Quanto o conteúdo começa à direita do fio, no computador: na linha do tempo a miniatura do laudo fica pendurada
 * entre o fio e a folha (84); em Exames, 32; nas tarefas, 36, alinhado com o nome no topo curto.
 */
export const RECUO_DO_FIO: Record<TipoDoTopo, number> = { grande: 84, secao: 32, tarefa: 36 }

/**
 * Onde o fio da tela passa, para a lista receber o fio que sai da pipa: `x` é o --fio-x de uma lista que começa
 * na borda esquerda da tela, e `recuo` é onde o conteúdo de cada item começa (no telefone, 20 à direita do fio).
 */
export function useFioDaCasa(): { x: number; recuo: number } {
  const casa = useContext(ContextoDaCasa)
  const telefone = useArranjo() === 'telefone'
  if (telefone) return { x: 28, recuo: 48 }
  const x = casa?.xDoFio ?? X_DO_FIO.grande
  return { x, recuo: x + (casa?.recuoDoFio ?? RECUO_DO_FIO.grande) }
}

/**
 * No computador, a vertical do fio de uma coluna de tarefa (o laudo, a conferência, o registro, o cartão): a borda
 * esquerda da coluna no quadro, mais `deslocamento` (o fio passa 36 px antes dela). A tela passa o `x` ao topo
 * (`useAjustarTopo({ xDoFio })`): a pipa cai no fio em qualquer largura, e o laudo e o registro têm a mesma geometria.
 * `coluna` é uma ref de função: a coluna pode trocar de elemento (buscando, falha, o registro) e a medida acompanha.
 */
export function useFioDaColuna<T extends HTMLElement>(ligado: boolean, deslocamento: number): { coluna: (no: T | null) => void; x: number | undefined } {
  const [no, setNo] = useState<T | null>(null)
  const [x, setX] = useState<number | undefined>(undefined)
  useLayoutEffect(() => {
    if (!ligado || !no) return
    const medir = () => {
      // O quadro é o <main> da moldura: o corpo e o conteúdo do topo começam na mesma borda.
      const quadro = no.closest('main')?.getBoundingClientRect().left ?? 0
      setX(Math.round(no.getBoundingClientRect().left - quadro) + deslocamento)
    }
    medir()
    window.addEventListener('resize', medir)
    const observador = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(medir)
    observador?.observe(no)
    return () => {
      window.removeEventListener('resize', medir)
      observador?.disconnect()
    }
  }, [ligado, no, deslocamento])
  return { coluna: setNo, x: ligado ? x : undefined }
}
