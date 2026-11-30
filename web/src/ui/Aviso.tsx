import type { HTMLAttributes, ReactNode } from 'react'
import css from './aviso.module.css'

/**
 * falha: o que houve e o que fazer; o leitor de tela ouve na hora.
 * pergunta: a tela pergunta antes de guardar ("É 51 mesmo?"), com as respostas em `acoes`.
 * nota: informação que não interrompe (sobre o Petróleo claro).
 */
export type TomDoAviso = 'falha' | 'pergunta' | 'nota'

export interface PropsDoAviso extends Omit<HTMLAttributes<HTMLDivElement>, 'title'> {
  tom?: TomDoAviso
  /** A primeira frase, em negrito: o problema ou a pergunta. */
  titulo?: ReactNode
  /** Os botões da resposta, embaixo do texto. */
  acoes?: ReactNode
}

export function Aviso({ tom = 'falha', titulo, acoes, children, className, role, ...resto }: PropsDoAviso) {
  const papel = role ?? (tom === 'nota' ? 'status' : 'alert')
  return (
    <div className={[css.aviso, tom === 'nota' ? css.nota : null, className].filter(Boolean).join(' ')} role={papel} {...resto}>
      {titulo ? <strong className={css.titulo}>{titulo}</strong> : null}
      {children ? <span className={css.corpo}>{children}</span> : null}
      {acoes ? <div className={css.acoes}>{acoes}</div> : null}
    </div>
  )
}
