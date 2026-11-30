import { useEffect, useId, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import css from './dialogo.module.css'
import { Ficticio } from './Folha.tsx'

export interface PropsDoDialogo {
  aberto: boolean
  /** Esc, clique no véu ou o botão de fechar. Quem abriu decide o que fazer. */
  aoFechar: () => void
  titulo: ReactNode
  children?: ReactNode
  /** Os botões, embaixo. No telefone ficam um embaixo do outro, na largura toda. */
  acoes?: ReactNode
  /** "Só dado fictício" ao lado do título (o diálogo cobre o aviso da tela). Padrão: sim. */
  comFicticio?: boolean
  /** Clicar no véu fecha. Desligue quando fechar sem querer perderia o que foi digitado. */
  fechaNoVeu?: boolean
  className?: string
}

/**
 * Ao fechar, o foco volta para quem abriu. Se quem abriu saiu da tela (a folha da conta abriu por um botão que só existe
 * no telefone, e a janela cresceu; a ação apagou a linha), o foco vai ao conteúdo da página, e não ao alto do documento.
 */
function devolverOFoco(quemAbriu: HTMLElement | null): void {
  if (quemAbriu?.isConnected && quemAbriu.getClientRects().length > 0) {
    quemAbriu.focus()
    return
  }
  const conteudo = document.getElementById('conteudo') ?? document.querySelector<HTMLElement>('main')
  if (!conteudo) return
  if (!conteudo.hasAttribute('tabindex')) conteudo.setAttribute('tabindex', '-1')
  conteudo.focus({ preventScroll: true })
}

/**
 * Diálogo com o foco preso dentro dele: abre como janela modal do navegador (o resto da tela fica inerte), Esc
 * fecha, e ao fechar o foco volta para onde estava.
 */
export function Dialogo({
  aberto,
  aoFechar,
  titulo,
  children,
  acoes,
  comFicticio = true,
  fechaNoVeu = true,
  className,
}: PropsDoDialogo) {
  const ref = useRef<HTMLDialogElement | null>(null)
  const voltarPara = useRef<HTMLElement | null>(null)
  const idDoTitulo = useId()
  const aoFecharAtual = useRef(aoFechar)
  aoFecharAtual.current = aoFechar

  useEffect(() => {
    const dialogo = ref.current
    if (!dialogo) return
    if (aberto && !dialogo.open) {
      voltarPara.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
      if (typeof dialogo.showModal === 'function') dialogo.showModal()
      else dialogo.setAttribute('open', '')
      // A página de trás não rola enquanto a folha está aberta.
      document.documentElement.style.overflow = 'hidden'
    }
    if (!aberto && dialogo.open) {
      if (typeof dialogo.close === 'function') dialogo.close()
      else dialogo.removeAttribute('open')
    }
  }, [aberto])

  useEffect(() => {
    const dialogo = ref.current
    if (!dialogo) return
    const aoCancelar = (evento: Event) => {
      evento.preventDefault()
      aoFecharAtual.current()
    }
    const aoTerminar = () => {
      document.documentElement.style.overflow = ''
      devolverOFoco(voltarPara.current)
      voltarPara.current = null
    }
    dialogo.addEventListener('cancel', aoCancelar)
    dialogo.addEventListener('close', aoTerminar)
    return () => {
      dialogo.removeEventListener('cancel', aoCancelar)
      dialogo.removeEventListener('close', aoTerminar)
      document.documentElement.style.overflow = ''
    }
  }, [])

  // No fim do documento: fora do topo escuro e de qualquer superfície que mudaria as cores da folha.
  return createPortal(
    <dialog
      ref={ref}
      className={[css.dialogo, className].filter(Boolean).join(' ')}
      aria-labelledby={idDoTitulo}
      onClick={(evento) => {
        // O clique no véu chega no próprio elemento do diálogo, fora da folha.
        if (!fechaNoVeu || evento.target !== ref.current) return
        const caixa = ref.current.getBoundingClientRect()
        const dentro =
          evento.clientX >= caixa.left && evento.clientX <= caixa.right && evento.clientY >= caixa.top && evento.clientY <= caixa.bottom
        if (!dentro) aoFechar()
      }}
    >
      {aberto ? (
        <>
          <div className={css.cabeca}>
            <h2 className={css.titulo} id={idDoTitulo}>
              {titulo}
            </h2>
            {comFicticio ? <Ficticio className={css.ficticio} /> : null}
          </div>
          {children ? <div className={css.corpo}>{children}</div> : null}
          {acoes ? <div className={css.acoes}>{acoes}</div> : null}
        </>
      ) : null}
    </dialog>,
    document.body,
  )
}
