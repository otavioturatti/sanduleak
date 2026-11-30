import { useId } from 'react'
import css from './fio.module.css'

export interface PropsDaFioEntrada {
  /**
   * O caminho, quando a tela desenha o próprio (a curva de Exames vira o eixo do tempo). Sem isso, a cena calcula:
   * da pipa marcada com `pontaDoFio` até a primeira lista do fio que recebe a entrada.
   */
  d?: string
  /** Onde o topo escuro acaba (y, em px): acima, o fio é claro; abaixo, Petróleo forte. Só com `d`. */
  fundo?: number
  /** Tamanho da área do desenho, com `d`. */
  largura?: number
  altura?: number
}

/**
 * O fio de entrada: o mesmo caminho duas vezes, recortado no escuro e no claro. Fica por cima do topo, fora do
 * caminho do clique. A cena mede o comprimento para a ponta descer junto com o resto do fio.
 */
export function FioEntrada({ d, fundo = 0, largura = 0, altura = 0 }: PropsDaFioEntrada) {
  const base = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const manual = d !== undefined
  return (
    <svg
      className={css.entrada}
      data-fio-entrada={manual ? 'manual' : 'auto'}
      aria-hidden="true"
      focusable="false"
      width={largura}
      height={altura}
      viewBox={manual ? `0 0 ${largura} ${altura}` : undefined}
    >
      <defs>
        <clipPath id={`${base}-escuro`}>
          <rect x="0" y="0" width={largura} height={Math.max(0, fundo)} />
        </clipPath>
        <clipPath id={`${base}-claro`}>
          <rect x="0" y={Math.max(0, fundo)} width={largura} height={Math.max(0, altura - fundo)} />
        </clipPath>
      </defs>
      <path className={css.noEscuro} clipPath={`url(#${base}-escuro)`} d={d ?? ''} />
      <path className={css.noClaro} clipPath={`url(#${base}-claro)`} d={d ?? ''} />
    </svg>
  )
}
