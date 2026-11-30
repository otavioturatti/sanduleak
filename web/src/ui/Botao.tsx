import type { ButtonHTMLAttributes, MouseEvent, ReactNode } from 'react'
import { Link, type LinkProps } from 'react-router'
import css from './botao.module.css'

/** principal: a ação da tela (uma por tela). contorno: a segunda ação. neutro: ações de apoio ("Ver", "Não é exame"). */
export type VarianteDoBotao = 'principal' | 'contorno' | 'neutro'

export interface FormaDoBotao {
  variante?: VarianteDoBotao
  /** Ocupa a largura toda (telefone, doca). */
  cheio?: boolean
  /** 48 px de altura: a ação principal no telefone. */
  alto?: boolean
  /** 36 px no computador (barra do visor, linha recolhida); no telefone continua com 44. */
  compacto?: boolean
}

export function classesDoBotao(forma: FormaDoBotao, extra?: string, carregando?: boolean): string {
  const { variante = 'principal', cheio, alto, compacto } = forma
  return [
    css.botao,
    variante === 'contorno' && css.contorno,
    variante === 'neutro' && css.neutro,
    cheio && css.cheio,
    alto && css.alto,
    compacto && css.compacto,
    carregando && css.carregando,
    extra,
  ]
    .filter(Boolean)
    .join(' ')
}

export interface PropsDoBotao extends FormaDoBotao, ButtonHTMLAttributes<HTMLButtonElement> {
  /**
   * A ação está andando: o botão não aceita outro clique, continua com o foco e avisa o leitor de tela.
   * Mostra `textoCarregando` no lugar do rótulo ("Guardando").
   */
  carregando?: boolean
  textoCarregando?: ReactNode
}

export function Botao({
  variante,
  cheio,
  alto,
  compacto,
  carregando = false,
  textoCarregando,
  className,
  type = 'button',
  onClick,
  children,
  'aria-disabled': desligadoPorFora,
  'aria-busy': andandoPorFora,
  ...resto
}: PropsDoBotao) {
  // Carregando não usa `disabled`: o botão desligado perde o foco, e quem usa teclado ficaria sem saber onde está.
  // Ele continua na cor da variante, com o fio fiado embaixo do rótulo (botao.module.css): não parece desligado.
  const aoClicar = (evento: MouseEvent<HTMLButtonElement>) => {
    if (carregando) {
      evento.preventDefault()
      return
    }
    onClick?.(evento)
  }
  return (
    <button
      type={type}
      className={classesDoBotao({ variante, cheio, alto, compacto }, className, carregando)}
      onClick={aoClicar}
      {...resto}
      // Depois do resto: o aria-disabled de quem chama não apaga o do carregando (o leitor de tela ouve os dois).
      aria-disabled={carregando || desligadoPorFora || undefined}
      aria-busy={carregando || andandoPorFora || undefined}
    >
      {carregando && textoCarregando ? textoCarregando : children}
    </button>
  )
}

export interface PropsDoLinkBotao extends FormaDoBotao, LinkProps {}

/** Link com cara de botão: leva a outra tela ("Enviar documento", "Ver em Exames"). */
export function LinkBotao({ variante, cheio, alto, compacto, className, ...resto }: PropsDoLinkBotao) {
  return <Link className={classesDoBotao({ variante, cheio, alto, compacto }, className)} {...resto} />
}
