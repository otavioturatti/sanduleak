import {
  Children,
  isValidElement,
  useLayoutEffect,
  type AnimationEvent,
  type CSSProperties,
  type HTMLAttributes,
  type ReactNode,
  type Ref,
} from 'react'
import { CenaDoFio, useCenaDoFio } from './CenaDoFio.tsx'
import css from './fio.module.css'

const px = (n: number) => `${n}px`

export interface PropsDoFio extends HTMLAttributes<HTMLElement> {
  /** Distância do fio até a borda esquerda da lista, em px (pode ser negativa: o fio passa fora da lista). */
  x: number
  /** Altura do ponto dentro de cada item: o meio da linha do título. Padrão 30. */
  py?: number
  /** Vão entre itens. Padrão 14. */
  entre?: number
  /** O fio segue para baixo do último item, até o fim da tela (linha do tempo). */
  continua?: boolean
  /** É esta lista que recebe o fio que sai da pipa. Padrão: sim. Num segundo fio da mesma tela, não. */
  recebeAEntrada?: boolean
  /** Lista numerada (ol), sem número (ul) ou só um bloco (div). Padrão: ol. */
  como?: 'ol' | 'ul' | 'div'
  ref?: Ref<HTMLElement>
}

/**
 * O fio em fluxo: uma lista em que cada item é um ponto pendurado no fio. A ponta desce de uma vez quando a tela
 * abre e continua quando a lista cresce (a cena mede de novo quando os itens mudam).
 */
export function Fio({
  x,
  py,
  entre,
  continua,
  recebeAEntrada = true,
  como: Elemento = 'ol',
  className,
  style,
  children,
  ...resto
}: PropsDoFio) {
  const cena = useCenaDoFio()
  const assinatura = Children.toArray(children)
    .map((filho) => (isValidElement(filho) ? String(filho.key) : ''))
    .join('|')
  useLayoutEffect(() => {
    cena?.pedirMedida()
  }, [cena, assinatura])

  const estilo = {
    '--fio-x': px(x),
    ...(py === undefined ? {} : { '--py': px(py) }),
    ...(entre === undefined ? {} : { '--entre': px(entre) }),
    ...style,
  } as CSSProperties
  const lista = (
    <Elemento
      className={[css.fio, continua ? css.continua : null, className].filter(Boolean).join(' ')}
      style={estilo}
      data-fio=""
      data-fio-alvo={recebeAEntrada ? '' : undefined}
      {...(resto as HTMLAttributes<HTMLElement>)}
    >
      {children}
    </Elemento>
  )
  // Sem cena em volta (uma peça solta): a lista é a própria cena, sem fio de entrada.
  if (!cena) return <CenaDoFio entrada={false}>{lista}</CenaDoFio>
  return lista
}

/**
 * normal: um registro, um passo. aceso: o que pede atenção (um só por tela; o ponto pulsa quando o fio chega).
 * futuro: o que ainda vai acontecer (ponto vazado). semPonto: o fio passa direto.
 * fiando: a página em leitura, o fio sendo fiado até ela, sem número.
 */
export type EstadoDoFioItem = 'normal' | 'aceso' | 'futuro' | 'semPonto' | 'fiando'

export interface PropsDoFioItem extends HTMLAttributes<HTMLElement> {
  estado?: EstadoDoFioItem
  /** O fio acaba neste ponto. */
  fim?: boolean
  /** O ponto aceso pulsa três vezes quando o fio chega. Padrão: sim, no aceso. */
  pulsa?: boolean
  /** Fiando há mais de 30 s: o fio fica inteiro e para de se mexer ("Ainda lendo"). */
  jaFiado?: boolean
  /** Altura do ponto dentro do item, quando difere da lista. */
  py?: number
  /** Vão até o item de cima, quando difere da lista (fiando pede 48 ou mais). */
  antes?: number
  /** Quanto o fio segue abaixo deste item. */
  depois?: number
  /** Só para item fora de uma lista (a doca do telefone): a distância do fio até a borda esquerda. */
  x?: number
  como?: 'li' | 'div'
  ref?: Ref<HTMLElement>
}

/**
 * O pulso do aceso toca uma vez por ponto. A cena tira e põe a marca da descida a cada medida (a lista mudou), o que
 * recomeçaria o pulso; marcado no próprio elemento, fora do React, o ponto não pulsa de novo enquanto existir.
 */
function marcarQuePulsou(evento: AnimationEvent<HTMLSpanElement>): void {
  if (evento.pseudoElement === '::after') evento.currentTarget.setAttribute('data-pulsou', '')
}

const CLASSE_DO_ESTADO: Record<EstadoDoFioItem, string | undefined> = {
  normal: undefined,
  aceso: css.aceso,
  futuro: css.futuro,
  semPonto: css.semPonto,
  fiando: css.fiando,
}

export function FioItem({
  estado = 'normal',
  fim,
  pulsa,
  jaFiado,
  py,
  antes,
  depois,
  x,
  como: Elemento = 'li',
  className,
  style,
  children,
  ...resto
}: PropsDoFioItem) {
  const comPulso = pulsa ?? estado === 'aceso'
  const estilo = {
    ...(py === undefined ? {} : { '--py': px(py) }),
    ...(antes === undefined ? {} : { '--antes': px(antes) }),
    ...(depois === undefined ? {} : { '--depois': px(depois) }),
    ...(x === undefined ? {} : { '--fio-x': px(x) }),
    ...style,
  } as CSSProperties
  const classes = [
    css.item,
    CLASSE_DO_ESTADO[estado],
    fim ? css.fim : null,
    jaFiado ? css.jaFiado : null,
    className,
  ]
    .filter(Boolean)
    .join(' ')
  return (
    <Elemento className={classes} style={estilo} data-fio-item="" {...(resto as HTMLAttributes<HTMLElement>)}>
      {estado === 'semPonto' ? null : (
        <span
          className={[css.ponto, comPulso ? css.pulsa : null].filter(Boolean).join(' ')}
          aria-hidden="true"
          onAnimationEnd={comPulso ? marcarQuePulsou : undefined}
        />
      )}
      {children}
    </Elemento>
  )
}

export interface PropsDaFioData extends HTMLAttributes<HTMLParagraphElement> {
  /** Em Redonda, 24 px: "05 set". */
  principal: ReactNode
  /** Embaixo, em apoio: "2025". */
  apoio?: ReactNode
}

/** A data ao lado do fio, alinhada com o ponto. A tela dá a posição (left e width) no próprio CSS. */
export function FioData({ principal, apoio, className, ...resto }: PropsDaFioData) {
  return (
    <p className={[css.data, className].filter(Boolean).join(' ')} {...resto}>
      <span className={css.dataPrincipal}>{principal}</span>
      {apoio ? <span className={css.dataApoio}>{apoio}</span> : null}
    </p>
  )
}

export interface PropsDoFioPasso extends Omit<PropsDoFioItem, 'children' | 'title'> {
  titulo: ReactNode
  detalhe?: ReactNode
}

/** Um passo no fio, sem cartão: o que já foi feito ("Link aberto neste computador") ou o que vem depois. */
export function FioPasso({ titulo, detalhe, className, ...resto }: PropsDoFioPasso) {
  return (
    <FioItem className={[css.passo, className].filter(Boolean).join(' ')} {...resto}>
      <span className={css.passoTitulo}>{titulo}</span>
      {detalhe ? <span className={css.passoDetalhe}>{detalhe}</span> : null}
    </FioItem>
  )
}
