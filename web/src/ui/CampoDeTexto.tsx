import { useId, type ReactNode, type Ref, type TextareaHTMLAttributes } from 'react'
import campo from './campo.module.css'
import css from './campoDeTexto.module.css'

/** Como o back conta: sem os espaços das pontas. */
export function contarCaracteres(texto: string): number {
  return texto.trim().length
}

const numero = new Intl.NumberFormat('pt-BR')

export interface PropsDoCampoDeTexto
  extends Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, 'value' | 'defaultValue' | 'onChange' | 'children'> {
  rotulo: ReactNode
  valor: string
  aoMudar: (valor: string) => void
  /** Até quantos caracteres o back aceita. Com limite, aparece o contador "77 de 1.000". */
  limite?: number
  ajuda?: ReactNode
  /** Outro problema, dito em texto (o de passar do limite a peça já diz sozinha). */
  erro?: ReactNode
  className?: string
  ref?: Ref<HTMLTextAreaElement>
}

export function CampoDeTexto({
  rotulo,
  valor,
  aoMudar,
  limite,
  ajuda,
  erro,
  className,
  id,
  disabled,
  ref,
  ...resto
}: PropsDoCampoDeTexto) {
  const automatico = useId()
  const idDoCampo = id ?? `texto-${automatico}`
  const idDoContador = `${idDoCampo}-contador`
  const idDoProblema = `${idDoCampo}-problema`
  const idDaAjuda = `${idDoCampo}-ajuda`
  const usados = contarCaracteres(valor)
  const passou = limite !== undefined && usados > limite
  const problema: ReactNode =
    erro ??
    (passou && limite !== undefined ? (
      <>
        <strong>O texto passou {numero.format(usados - limite)} caracteres do limite.</strong> Corte um trecho para
        guardar; o que você escreveu continua aqui.
      </>
    ) : null)

  const descritoPor = [ajuda && idDaAjuda, problema && idDoProblema, limite !== undefined && idDoContador]
    .filter(Boolean)
    .join(' ')

  return (
    <div className={className}>
      <label className={campo.rotulo} htmlFor={idDoCampo}>
        {rotulo}
      </label>
      {ajuda ? (
        <p className={campo.ajuda} id={idDaAjuda}>
          {ajuda}
        </p>
      ) : null}
      <div className={[css.caixa, passou || erro ? css.passou : null, disabled ? css.desligado : null].filter(Boolean).join(' ')}>
        <textarea
          {...resto}
          ref={ref}
          id={idDoCampo}
          className={css.texto}
          value={valor}
          onChange={(evento) => aoMudar(evento.target.value)}
          disabled={disabled}
          aria-invalid={passou || erro ? true : undefined}
          aria-describedby={descritoPor || undefined}
        />
      </div>
      {problema || limite !== undefined ? (
        <div className={css.sob}>
          {problema ? (
            <p className={css.problema} id={idDoProblema} role="alert">
              {problema}
            </p>
          ) : null}
          {limite !== undefined ? (
            <p className={[css.contador, passou ? css.contadorPassou : null].filter(Boolean).join(' ')} id={idDoContador}>
              {numero.format(usados)} de {numero.format(limite)}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
