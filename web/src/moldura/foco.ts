// O foco nas telas de tarefa (a5, B9): no computador, o primeiro campo da tarefa já abre com o foco, e a pessoa
// começa a digitar sem procurar o campo. No telefone não: o teclado subiria e cobriria a tela antes de a pessoa ler.
import { useEffect, type RefObject } from 'react'
import { useArranjo } from '../estilo/arranjo.ts'

/** O foco está em algum lugar de verdade (não perdido no `body` nem num elemento que saiu da página). */
export function focoEmAlgumLugar(): boolean {
  const ativo = typeof document === 'undefined' ? null : document.activeElement
  return ativo !== null && ativo !== document.body && ativo.isConnected
}

/**
 * Leva o foco ao campo quando a tela abre, só no computador e só se nada já está com o foco (a tela que veio de um
 * clique num campo, ou o diálogo aberto, ficam como estão). Sem rolar: o campo da tarefa já abre à vista.
 */
export function useFocoAoAbrir(campo: RefObject<HTMLElement | null>, ligado = true): void {
  const computador = useArranjo() === 'computador'
  useEffect(() => {
    if (!ligado || !computador || focoEmAlgumLugar()) return
    campo.current?.focus({ preventScroll: true })
    // Só na abertura: a pessoa que saiu do campo depois não é puxada de volta.
  }, [ligado])
}
