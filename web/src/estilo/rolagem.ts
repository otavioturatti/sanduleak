// Uma parte da tela que rola por dentro (a coluna ao lado da linha do tempo, a coluna do laudo): só quando o conteúdo
// não cabe nela é que ela entra na ordem do teclado, para quem não usa mouse também conseguir rolar.
import { useLayoutEffect, useState, type RefObject } from 'react'

/** Verdadeiro quando o conteúdo passa da altura do elemento (ele rola por dentro). */
export function useRolaPorDentro(elemento: RefObject<HTMLElement | null>, ligado: boolean): boolean {
  const [rola, setRola] = useState(false)
  useLayoutEffect(() => {
    const no = elemento.current
    if (!no || !ligado) return
    const medir = () => setRola(no.scrollHeight > no.clientHeight + 1)
    medir()
    window.addEventListener('resize', medir)
    const observador = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(medir)
    observador?.observe(no)
    for (const filho of no.children) observador?.observe(filho)
    return () => {
      window.removeEventListener('resize', medir)
      observador?.disconnect()
    }
  })
  return rola
}
