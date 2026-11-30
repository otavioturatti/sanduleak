import type { CSSProperties, HTMLAttributes } from 'react'
import { NOME_DO_PRODUTO } from '../config.ts'
import css from './marca.module.css'

/**
 * A ponta da pipa, onde o fio sai: no pé do desenho, um pouco à esquerda do meio (117 de 236 na largura).
 * O fio de entrada (FioEntrada) mede a pipa marcada com `data-ponta-do-fio` e sai daqui.
 */
export const PONTA_DA_PIPA = { x: 117 / 236, y: 1 } as const
/** Largura da pipa para uma altura: a proporção do desenho da marca. */
export function larguraDaPipa(altura: number): number {
  return (altura * 236) / 408.5
}

interface PropsComAltura extends Omit<HTMLAttributes<HTMLSpanElement>, 'children'> {
  /** Altura em px; a largura sai da proporção do desenho. Sem altura, quem usa dá no próprio CSS. */
  altura?: number
}

export interface PropsDaPipa extends PropsComAltura {
  /** É desta pipa que o fio de entrada sai (uma por tela). */
  pontaDoFio?: boolean
}

/** A pipa da marca. Desenho: sem nome para o leitor de tela (a tela diz em texto o que importa). */
export function Pipa({ altura, pontaDoFio, className, style, ...resto }: PropsDaPipa) {
  return (
    <span
      aria-hidden="true"
      className={[css.pipa, className].filter(Boolean).join(' ')}
      style={altura === undefined ? style : { height: altura, ...style }}
      data-ponta-do-fio={pontaDoFio ? '' : undefined}
      {...resto}
    />
  )
}

/** A palavra "sanduleak", desenho da marca, lida como o nome do produto. */
export function PalavraDaMarca({ altura, className, style, ...resto }: PropsComAltura) {
  return (
    <span
      role="img"
      aria-label={NOME_DO_PRODUTO}
      className={[css.palavra, className].filter(Boolean).join(' ')}
      style={altura === undefined ? style : { height: altura, ...style }}
      {...resto}
    />
  )
}

/** A estrela da marca, sozinha (a constelação usa a mesma). Só no céu: nunca em selo nem marcador. */
export function DesenhoDaEstrela({ altura, className, style, ...resto }: PropsComAltura) {
  return (
    <span
      aria-hidden="true"
      className={[css.estrela, className].filter(Boolean).join(' ')}
      style={altura === undefined ? style : { height: altura, ...(style as CSSProperties) }}
      {...resto}
    />
  )
}

export const classeDaEstrela = css.estrela
