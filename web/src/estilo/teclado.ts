// O teclado do telefone: quando ele abre, sobra pouca tela. As telas de tarefa usam isto para levar o campo da vez e o
// botão principal para a parte que continua à vista (o navegador sobe só o campo com o foco, não o botão).
import { useEffect, useState, type RefObject } from 'react'

/** Verdadeiro quando um campo tem o foco e o teclado do telefone tomou parte da janela. */
export function useTecladoAberto(telefone: boolean): boolean {
  const [aberto, setAberto] = useState(false)
  useEffect(() => {
    const visivel = window.visualViewport
    if (!telefone || !visivel) return
    const medir = () => {
      const campo = document.activeElement instanceof HTMLInputElement || document.activeElement instanceof HTMLTextAreaElement
      setAberto(campo && (window.innerHeight - visivel.height > 120 || visivel.height < 560))
    }
    medir()
    visivel.addEventListener('resize', medir)
    document.addEventListener('focusin', medir)
    document.addEventListener('focusout', medir)
    return () => {
      visivel.removeEventListener('resize', medir)
      document.removeEventListener('focusin', medir)
      document.removeEventListener('focusout', medir)
    }
  }, [telefone])
  return aberto
}

/**
 * Com o teclado aberto, a folha da vez sobe até o alto da parte visível: do rótulo do primeiro campo ao botão
 * principal, tudo fica à vista sem a pessoa rolar entre um e outro.
 */
export function useFolhaAVistaComOTeclado(folha: RefObject<HTMLElement | null>, telefone: boolean): void {
  const aberto = useTecladoAberto(telefone)
  useEffect(() => {
    if (aberto) folha.current?.scrollIntoView({ block: 'start' })
  }, [aberto, folha])
}
