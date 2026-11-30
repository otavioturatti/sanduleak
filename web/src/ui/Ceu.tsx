import type { CSSProperties, HTMLAttributes, Ref } from 'react'

type ElementoDoCeu = 'div' | 'header' | 'section' | 'main' | 'footer'

export interface PropsDoCeu extends HTMLAttributes<HTMLElement> {
  como?: ElementoDoCeu
  /**
   * O céu anda em camadas e algumas estrelas cintilam devagar. Só no topo grande e nas telas de céu inteiro
   * (entrar, escolher a criança); topo curto e doca ficam parados.
   */
  anda?: boolean
  /** Cor do fundo, quando não é o Petróleo escuro: a clareira das estrelas e dos textos usa a mesma. */
  fundo?: string
  ref?: Ref<HTMLElement>
}

/**
 * O campo escuro com o céu da marca: estrelas pequenas e apagadas em três profundidades (estilo/gerado/ceu.css).
 * Marca a superfície como escura (classe global "escuro"): as peças dentro trocam de cor sozinhas.
 */
export function Ceu({ como: Elemento = 'div', anda, fundo, className, style, ...resto }: PropsDoCeu) {
  const classes = ['escuro', 'ceu-fundo', anda ? 'ceu-anda' : null, className].filter(Boolean).join(' ')
  const estilo = { backgroundColor: fundo ?? 'var(--escuro)', ...(fundo ? { '--fundo-ceu': fundo } : {}), ...style } as CSSProperties
  return <Elemento className={classes} style={estilo} {...(resto as HTMLAttributes<HTMLElement>)} />
}
