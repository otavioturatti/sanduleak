// A tela inteira de céu, sem criança aberta (maquetes/60-entrar.html): entrar, escolher a criança, criar o histórico,
// aguardar o vínculo, sair, "não encontramos" e as falhas que tomam a tela. O céu ocupa a tela, a pipa aparece grande
// e o fio desce até o passo em que a pessoa está; só esse passo é papel branco.
//
// O escuro fica só onde há texto sobre o céu (o alto, a constelação, os passos de texto): uma folha branca pousada
// no céu não herda botão, rótulo e ajuda da versão escura, e o fio pinta os pontos claros por conta própria.
import { useEffect, type ReactNode } from 'react'
import { NOME_DO_PRODUTO } from '../config.ts'
import { useMenosMovimento } from '../estilo/movimento.ts'
import css from './ceuInteiro.module.css'
import { Constelacao, type PropsDaConstelacao } from './Constelacao.tsx'
import { Ficticio, Folha } from './Folha.tsx'
import { CenaDoFio } from './fio/CenaDoFio.tsx'
import { Fio, FioItem, type PropsDoFio, type PropsDoFioItem } from './fio/Fio.tsx'
import { PalavraDaMarca, Pipa } from './Marca.tsx'

/** O nome da página na aba do navegador, para quem usa leitor de tela saber onde está antes de ler a tela. */
export function useNomeDaPagina(nome: string | undefined): void {
  useEffect(() => {
    if (!nome) return
    const antes = document.title
    document.title = `${nome} | ${NOME_DO_PRODUTO}`
    return () => {
      document.title = antes
    }
  }, [nome])
}

/** padrao: pipa grande e título de 52 px. criar: pipa e título menores, o formulário começa mais alto. espera: o nome da criança no título. */
export type ArranjoDoCeu = 'padrao' | 'criar' | 'espera'

export interface PropsDoCeuInteiro {
  /** O nome da página na aba do navegador. Padrão: o título, quando é texto. */
  nomeDaPagina?: string
  titulo: ReactNode
  /** O título grande é o h1 (padrão). Em "Entrar" o h1 é o da folha, e o de cima é a frase do produto. */
  tituloEhH1?: boolean
  apoio?: ReactNode
  /** Embaixo do apoio, ainda no alto: o campo que filtra a lista. */
  noAlto?: ReactNode
  /** No alto à direita, depois de "Só dado fictício": quem usa e as saídas. */
  direita?: ReactNode
  /** A constelação, à direita do título (só no computador largo). */
  constelacao?: ReactNode
  arranjo?: ArranjoDoCeu
  /** O céu anda (padrão). Criar o histórico fica parado: a folha é grande. */
  anda?: boolean
  /** O título entra em foco antes de o fio descer. */
  emFoco?: boolean
  /** O alto fica preso e o corpo rola embaixo dele (muitas crianças). */
  presa?: boolean
  children?: ReactNode
}

export function CeuInteiro({
  nomeDaPagina,
  titulo,
  tituloEhH1 = true,
  apoio,
  noAlto,
  direita,
  constelacao,
  arranjo = 'padrao',
  anda = true,
  emFoco = false,
  presa = false,
  children,
}: PropsDoCeuInteiro) {
  useNomeDaPagina(nomeDaPagina ?? (typeof titulo === 'string' ? titulo : undefined))
  const menosMovimento = useMenosMovimento()
  const Titulo = tituloEhH1 ? 'h1' : 'p'
  const classes = [
    'ceu-fundo',
    anda ? 'ceu-anda' : null,
    css.tela,
    arranjo === 'criar' ? css.criar : null,
    arranjo === 'espera' ? css.espera : null,
    presa ? css.presa : null,
  ]
    .filter(Boolean)
    .join(' ')
  return (
    <CenaDoFio atraso={emFoco ? 0.9 : 0.3} className={css.cena}>
      <div className={classes}>
        {/* O céu vai de ponta a ponta; a marca, a folha e a constelação ficam no quadro de 1440 px, centrado. */}
        <div className={css.quadro} data-quadro="">
          <header className="escuro">
            <PalavraDaMarca className={css.marca} />
            <div className={css.direita}>
              <Ficticio />
              {direita}
            </div>
          </header>
          <Pipa pontaDoFio className={css.pipa} />
          <main className={css.principal}>
            <div className={`escuro ${css.alto}`}>
              <Titulo className={[css.titulo, emFoco && !menosMovimento ? css.emFoco : null].filter(Boolean).join(' ')}>{titulo}</Titulo>
              {apoio ? <p className={css.apoio}>{apoio}</p> : null}
              {noAlto}
            </div>
            {constelacao ? <div className={`escuro ${css.constelacao}`}>{constelacao}</div> : null}
            <div className={css.corpo}>{children}</div>
          </main>
        </div>
      </div>
    </CenaDoFio>
  )
}

/** O fio sobre o céu, com folha branca num dos passos: traço e pontos claros sem pôr o escuro na folha. */
export function FioNoCeu({ className, ...resto }: PropsDoFio) {
  return <Fio className={[css.fio, className].filter(Boolean).join(' ')} {...resto} />
}

export interface PropsDoPassoNoCeu {
  titulo: ReactNode
  detalhe?: ReactNode
  /** O que ainda vai acontecer: ponto vazado e fio mais apagado. */
  futuro?: boolean
  fim?: boolean
}

/** Um passo de texto no céu: o que já foi feito ("Link pedido") ou o que vem depois ("Digitar o código do SMS"). */
export function PassoNoCeu({ titulo, detalhe, futuro, fim }: PropsDoPassoNoCeu) {
  return (
    <FioItem
      estado={futuro ? 'futuro' : 'normal'}
      fim={fim}
      py={12}
      className={['escuro', css.passo, futuro ? css.futuro : null].filter(Boolean).join(' ')}
    >
      <span className={css.passoTitulo}>{titulo}</span>
      {detalhe ? <span className={css.passoDetalhe}>{detalhe}</span> : null}
    </FioItem>
  )
}

/** Um item do fio sobre o céu que não é passo de texto nem folha (o envio de criar o histórico): ponto claro. */
export function ItemNoCeu({ estado = 'normal', className, ...resto }: PropsDoFioItem) {
  const classes = ['escuro', estado === 'aceso' ? css.aceso : null, estado === 'futuro' ? css.futuro : null, className]
  return <FioItem estado={estado} className={classes.filter(Boolean).join(' ')} {...resto} />
}

export interface PropsDaTarefaNoCeu {
  /** O passo da vez: ponto aceso (um por tela). Falso: um passo já feito que ainda é folha (criar o histórico). */
  aceso?: boolean
  /** O ponto aceso pulsa quando o fio chega. Falso em tela de falha, que não chama atenção de novo. */
  pulsa?: boolean
  fim?: boolean
  /** O id do título da folha: a seção é nomeada por ele. */
  rotuloPor?: string
  className?: string
  children?: ReactNode
}

/** O passo atual: uma folha branca pendurada no fio. */
export function TarefaNoCeu({ aceso = true, pulsa, fim, rotuloPor, className, children }: PropsDaTarefaNoCeu) {
  return (
    <FioItem estado={aceso ? 'aceso' : 'normal'} pulsa={pulsa} fim={fim} className={[css.itemTarefa, aceso ? css.aceso : null].filter(Boolean).join(' ')}>
      <Folha como="section" className={[css.tarefa, className].filter(Boolean).join(' ')} aria-labelledby={rotuloPor}>
        {children}
      </Folha>
    </FioItem>
  )
}

export type PropsDaConstelacaoNoCeu = Omit<PropsDaConstelacao, 'forma' | 'viva'>

/**
 * A constelação grande das telas de céu inteiro: viva (as estrelas nascem e respiram), com o texto de apoio mais claro.
 * `reduzida`: a caixa a 0,7 com os rótulos maiores, para a janela baixa em que a grande encostaria na folha (criar).
 */
export function ConstelacaoNoCeu({ className, ...resto }: PropsDaConstelacaoNoCeu) {
  return <Constelacao viva forma="caixa" className={[css.cons, className].filter(Boolean).join(' ')} {...resto} />
}
