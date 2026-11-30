import type { HTMLAttributes, ImgHTMLAttributes, Ref } from 'react'
import { FICTICIO } from '../textos/comuns.ts'
import css from './folha.module.css'

type ElementoDaFolha = 'div' | 'article' | 'section' | 'aside' | 'form' | 'li'

export interface PropsDaFolha extends HTMLAttributes<HTMLElement> {
  /** O elemento HTML que a folha é (article para registro, form para tarefa). */
  como?: ElementoDaFolha
  /** Borda Petróleo forte: o registro novo ou o que pede atenção. */
  nova?: boolean
  /**
   * A folha inteira leva a outra tela. Marque o link que abre (o título) com `data-abre`: ele cobre a folha, e no
   * mouse, no foco e no dedo a borda escurece, o título sublinha e o ponto do fio do item acende.
   */
  abre?: boolean
  ref?: Ref<HTMLElement>
}

/** Folha branca pousada no campo. O espaço de dentro é de quem usa: cada tela dá o seu padding. */
export function Folha({ como: Elemento = 'div', nova, abre, className, ...resto }: PropsDaFolha) {
  const classes = [css.folha, nova ? css.nova : null, abre ? css.abre : null, className].filter(Boolean).join(' ')
  // Cada elemento tem o próprio tipo de ref; a folha só repassa.
  return <Elemento className={classes} {...(resto as HTMLAttributes<HTMLElement>)} />
}

export interface PropsDoPapel extends HTMLAttributes<HTMLDivElement> {
  ref?: Ref<HTMLDivElement>
}

/** A página do laudo, como foi enviada. Nada é marcado no papel. */
export function Papel({ className, ...resto }: PropsDoPapel) {
  return <div className={[css.papel, className].filter(Boolean).join(' ')} {...resto} />
}

export interface PropsDaMiniatura extends Omit<ImgHTMLAttributes<HTMLImageElement>, 'src'> {
  /** Endereço da imagem da primeira página. Nulo: o papel aparece vazio, no mesmo tamanho. */
  src: string | null
  /** 98 x 135, ao lado do registro novo; sem isso, 48 x 68, pendurada no ponto do fio. */
  grande?: boolean
  alt: string
}

export function Miniatura({ src, grande, className, alt, ...resto }: PropsDaMiniatura) {
  const classes = [css.miniatura, grande ? css.miniaturaGrande : null, className].filter(Boolean).join(' ')
  if (!src) return <span className={`${classes} ${css.miniaturaVazia}`} role="img" aria-label={alt} />
  return <img className={classes} src={src} alt={alt} loading="lazy" decoding="async" {...resto} />
}

/** "Só dado fictício": toda tela leva. */
export function Ficticio({ className, ...resto }: HTMLAttributes<HTMLSpanElement>) {
  return (
    <span className={[css.ficticio, className].filter(Boolean).join(' ')} {...resto}>
      {FICTICIO}
    </span>
  )
}
