import {
  useId,
  useLayoutEffect,
  useRef,
  type ChangeEvent,
  type CSSProperties,
  type InputHTMLAttributes,
  type ReactNode,
  type Ref,
} from 'react'
import css from './campo.module.css'
import { cursorDepoisDaMascara, mascararCodigo, mascararData } from './mascara.ts'

/** data: põe as barras sozinha (dd/mm/aaaa). codigo: só os 6 números do SMS. numero: teclado de números com vírgula. */
export type MascaraDoCampo = 'data' | 'codigo' | 'numero'

export interface PropsDoCampo
  extends Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'defaultValue' | 'onChange' | 'size' | 'children'> {
  /** Sempre visível, em cima do campo. */
  rotulo: ReactNode
  valor: string
  aoMudar: (valor: string) => void
  /** Texto de apoio logo abaixo ("A data vai até hoje"). */
  ajuda?: ReactNode
  /** Dentro da caixa, à direita ("%", "mg/dL"). O leitor de tela ouve junto com o campo. */
  unidade?: string
  /** O que deu errado e o que fazer, em texto. A caixa ganha borda grossa e o leitor de tela ouve na hora. */
  erro?: ReactNode
  /** Nota que muda com o que foi digitado ("Será guardado como 323.000 /mm³"). Anunciada sem interromper. */
  nota?: ReactNode
  mascara?: MascaraDoCampo
  /** Largura da caixa (px ou valor CSS). Sem isso, ocupa a linha. */
  largura?: number | string
  /** Na mesma linha da caixa, depois dela: os botões da decisão ("Guardar", "Não é exame"). */
  aoLado?: ReactNode
  /** Código do SMS em letra grande, na tela de entrar. */
  grande?: boolean
  className?: string
  ref?: Ref<HTMLInputElement>
}

const PADRAO_DA_MASCARA: Record<MascaraDoCampo, InputHTMLAttributes<HTMLInputElement>> = {
  data: { inputMode: 'numeric', placeholder: 'dd/mm/aaaa', maxLength: 10, autoComplete: 'off' },
  codigo: { inputMode: 'numeric', autoComplete: 'one-time-code', maxLength: 6, placeholder: '000000' },
  numero: { inputMode: 'decimal', autoComplete: 'off' },
}

function aplicar(mascara: MascaraDoCampo | undefined, texto: string): string {
  if (mascara === 'data') return mascararData(texto)
  if (mascara === 'codigo') return mascararCodigo(texto)
  return texto
}

export function Campo({
  rotulo,
  valor,
  aoMudar,
  ajuda,
  unidade,
  erro,
  nota,
  mascara,
  largura,
  aoLado,
  grande,
  className,
  id,
  disabled,
  ref,
  'aria-describedby': descritoPorFora,
  ...resto
}: PropsDoCampo) {
  const automatico = useId()
  const idDoCampo = id ?? `campo-${automatico}`
  const idDaUnidade = `${idDoCampo}-unidade`
  const idDoErro = `${idDoCampo}-erro`
  const idDaNota = `${idDoCampo}-nota`
  const idDaAjuda = `${idDoCampo}-ajuda`
  const interno = useRef<HTMLInputElement | null>(null)
  const cursorPendente = useRef<number | null>(null)

  useLayoutEffect(() => {
    const campo = interno.current
    const posicao = cursorPendente.current
    if (campo && posicao !== null && document.activeElement === campo) campo.setSelectionRange(posicao, posicao)
    cursorPendente.current = null
  })

  const aoDigitar = (evento: ChangeEvent<HTMLInputElement>) => {
    const bruto = evento.target.value
    if (mascara !== 'data' && mascara !== 'codigo') {
      aoMudar(bruto)
      return
    }
    const cursor = evento.target.selectionStart ?? bruto.length
    let digitosAntes = bruto.slice(0, cursor).replace(/\D/g, '').length
    let mascarado = aplicar(mascara, bruto)
    // Apagar só a barra não mudaria nada (a máscara a põe de volta): apaga também o número antes dela.
    if (mascarado === valor && bruto.length < valor.length && digitosAntes > 0) {
      const digitos = bruto.replace(/\D/g, '')
      mascarado = aplicar(mascara, digitos.slice(0, digitosAntes - 1) + digitos.slice(digitosAntes))
      digitosAntes -= 1
    }
    cursorPendente.current = cursorDepoisDaMascara(mascarado, digitosAntes)
    aoMudar(mascarado)
  }

  const juntarRef = (no: HTMLInputElement | null) => {
    interno.current = no
    if (typeof ref === 'function') ref(no)
    else if (ref) ref.current = no
  }

  const descritoPor = [descritoPorFora, unidade && idDaUnidade, erro && idDoErro, nota && idDaNota, ajuda && idDaAjuda]
    .filter(Boolean)
    .join(' ')

  const classesDaCaixa = [
    css.caixa,
    erro ? css.comErro : null,
    disabled ? css.desligado : null,
    mascara === 'codigo' ? css.codigo : null,
    grande ? css.grande : null,
    largura === undefined ? null : css.comLargura,
  ]
    .filter(Boolean)
    .join(' ')

  return (
    <div className={[css.bloco, className].filter(Boolean).join(' ')}>
      <label className={css.rotulo} htmlFor={idDoCampo}>
        {rotulo}
      </label>
      <div className={css.linha}>
        <div
          className={classesDaCaixa}
          style={largura === undefined ? undefined : ({ '--largura-do-campo': typeof largura === 'number' ? `${largura}px` : largura } as CSSProperties)}
          onMouseDown={(evento) => {
            // Clicar na unidade ou na borda põe o cursor no campo, como num campo inteiro.
            if (evento.target !== interno.current) {
              evento.preventDefault()
              interno.current?.focus()
            }
          }}
        >
          <input
            {...(mascara ? PADRAO_DA_MASCARA[mascara] : {})}
            {...resto}
            ref={juntarRef}
            id={idDoCampo}
            // Largura intrínseca mínima: quem decide a largura é a caixa, não o tamanho padrão do campo.
            size={1}
            className={css.entrada}
            value={valor}
            onChange={aoDigitar}
            disabled={disabled}
            aria-invalid={erro ? true : undefined}
            aria-describedby={descritoPor || undefined}
          />
          {unidade ? (
            <span className={css.unidade} id={idDaUnidade}>
              {unidade}
            </span>
          ) : null}
        </div>
        {aoLado}
      </div>
      {erro ? (
        <p className={css.erro} id={idDoErro} role="alert">
          {erro}
        </p>
      ) : null}
      {/* A região da nota fica sempre na página, vazia quando não há nota: o leitor de tela anuncia o que chega numa
          região que já existia, e quase nunca o que nasce junto com ela. */}
      <div className={css.regiaoDaNota} role="status">
        {nota ? (
          <p className={css.nota} id={idDaNota}>
            {nota}
          </p>
        ) : null}
      </div>
      {ajuda ? (
        <p className={css.ajuda} id={idDaAjuda}>
          {ajuda}
        </p>
      ) : null}
    </div>
  )
}

export type PropsDoCampoDeCodigo = Omit<PropsDoCampo, 'mascara'>

/** O código de 6 números do SMS: entrar num aparelho novo e baixar com o código do dia. */
export function CampoDeCodigo({ largura, grande, ...resto }: PropsDoCampoDeCodigo) {
  return <Campo mascara="codigo" grande={grande} largura={largura ?? (grande ? 232 : 150)} {...resto} />
}
