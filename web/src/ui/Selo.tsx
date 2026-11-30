import type { HTMLAttributes, ReactNode } from 'react'
import type { SeloDoRegistro } from '../api/modelos.ts'
import { SELOS, type TipoDeSelo } from '../textos/selos.ts'
import css from './selo.module.css'

export type { TipoDeSelo }

type PropsDoSelo = Omit<HTMLAttributes<HTMLSpanElement>, 'children'> &
  (
    | { /** O desenho do selo; o texto vem em `children`. */ tipo: TipoDeSelo; codigo?: never; children: ReactNode }
    | { /** Um selo do registro: o texto e o desenho saem de src/textos/selos.ts. */ codigo: SeloDoRegistro; tipo?: never; children?: ReactNode }
  )

export function Selo({ tipo, codigo, children, className, ...resto }: PropsDoSelo) {
  const doCodigo = codigo ? SELOS[codigo] : null
  const desenho: TipoDeSelo = tipo ?? doCodigo?.tipo ?? 'familia'
  return (
    <span className={[css.selo, css[desenho], className].filter(Boolean).join(' ')} {...resto}>
      {children ?? doCodigo?.texto}
    </span>
  )
}

/** Vários selos lado a lado, quebrando linha quando falta espaço. */
export function Selos({ children, className, ...resto }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={[css.selos, className].filter(Boolean).join(' ')} {...resto}>
      {children}
    </div>
  )
}
