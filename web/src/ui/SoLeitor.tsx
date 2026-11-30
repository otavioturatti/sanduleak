import type { HTMLAttributes } from 'react'
import comum from '../estilo/comum.module.css'

/** Texto que só o leitor de tela lê: o que a tela diz com desenho (o fio, a estrela acesa). */
export function SoLeitor({ className, ...resto }: HTMLAttributes<HTMLSpanElement>) {
  return <span className={[comum.soLeitor, className].filter(Boolean).join(' ')} {...resto} />
}
