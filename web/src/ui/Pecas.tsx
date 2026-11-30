import type { CSSProperties, ReactNode } from 'react'
import { Link } from 'react-router'
import { Folha } from './Folha.tsx'
import { FioItem, type PropsDoFioItem } from './fio/Fio.tsx'
import css from './pecas.module.css'

export interface PropsDoItemDeConferencia {
  /** O nome do exame. */
  titulo: ReactNode
  /** Nível do título, para não pular nível na tela. Padrão h3. */
  nivel?: 'h2' | 'h3'
  /** "1 de 2", ou "2 de 2, o leitor leu 12 UI/L". */
  contagem?: ReactNode
  /** O número que o leitor leu, já formatado com a unidade ("51 %"). Sem isso, o bloco "O leitor leu" não aparece. */
  lido?: ReactNode
  /** A referência impressa no laudo, como texto ("4,0 a 5,6 %"). Nunca interpretada. */
  referencia?: ReactNode
  rotuloDaReferencia?: string
  /** Por que o leitor deixou em dúvida, em palavras da leitura ("O leitor não tem certeza deste número."). */
  motivo?: ReactNode
  /** O valor da vez: borda Petróleo forte. */
  daVez?: boolean
  /** O campo, os botões da decisão e a pergunta, embaixo. */
  children?: ReactNode
  className?: string
}

/** Um valor em dúvida na conferência (maquetes/07-o-fio.html, conferir-c). Vai dentro de um FioItem. */
export function ItemDeConferencia({
  titulo,
  nivel: Titulo = 'h3',
  contagem,
  lido,
  referencia,
  rotuloDaReferencia = 'Referência impressa no laudo',
  motivo,
  daVez,
  children,
  className,
}: PropsDoItemDeConferencia) {
  return (
    <Folha como="article" nova={daVez} className={[css.item, className].filter(Boolean).join(' ')}>
      <header className={css.itemTopo}>
        <Titulo className={css.itemTitulo}>{titulo}</Titulo>
        {contagem ? <span className={css.itemContagem}>{contagem}</span> : null}
      </header>
      {lido ? (
        <div className={css.leu}>
          <div>
            <p className={css.rotulo}>O leitor leu</p>
            <p className={css.numero}>{lido}</p>
          </div>
          {referencia ? (
            <div>
              <p className={css.rotulo}>{rotuloDaReferencia}</p>
              <p className={css.referencia}>{referencia}</p>
            </div>
          ) : null}
        </div>
      ) : null}
      {motivo ? <p className={css.motivo}>{motivo}</p> : null}
      {children ? <div className={css.itemCorpo}>{children}</div> : null}
    </Folha>
  )
}

export interface AnoDaBarra {
  ano: string
  /** Âncora do separador do ano no fio ("#ano-2023"). */
  href: string
}

export interface PropsDaBarraDeAnos {
  anos: AnoDaBarra[]
  /** O ano que está na tela agora. */
  atual?: string
  /** Distância do alto da tela onde a barra fica presa (abaixo do topo encolhido). Padrão 108. */
  presaEm?: number
  /** Recuo da linha, para alinhar com as folhas da lista. */
  recuo?: number
  className?: string
}

/** Os anos dos documentos já carregados, presos no alto da lista; cada um leva ao seu separador no fio. */
export function BarraDeAnos({ anos, atual, presaEm, recuo = 0, className }: PropsDaBarraDeAnos) {
  return (
    <nav
      className={[css.anos, className].filter(Boolean).join(' ')}
      aria-label="Ir para o ano"
      style={presaEm === undefined ? undefined : ({ '--alto-da-barra-de-anos': `${presaEm}px` } as CSSProperties)}
    >
      <div className={css.anosDentro} style={{ marginLeft: recuo }}>
        <p className={css.anosRotulo}>Ir para</p>
        {anos.map(({ ano, href }) => (
          <a key={ano} href={href} aria-current={ano === atual ? 'true' : undefined}>
            {ano}
          </a>
        ))}
      </div>
    </nav>
  )
}

export interface PropsDaCriancaNoFio extends Omit<PropsDoFioItem, 'children' | 'estado'> {
  nome: string
  /** Para onde a linha leva (a linha do tempo, ou a tela da escola). */
  para: string
  /** O que espera quem usa nesta criança ("2 laudos esperam você conferir"). */
  pendencia?: ReactNode
  /** O papel de quem usa nesta criança ("Saúde, nível tudo", "Responsável", "Aguardando o time"). */
  papel: ReactNode
  /** O primeiro da fila (quem tem laudo esperando vem primeiro): ponto aceso. */
  aceso?: boolean
}

/**
 * Uma criança na lista do fio, sobre o céu: a linha inteira é o link, e responde como toda linha que abre (a folha
 * aparece num tom acima, o nome sublinha, o ponto do fio acende).
 */
export function CriancaNoFio({ nome, para, pendencia, papel, aceso, className, ...resto }: PropsDaCriancaNoFio) {
  return (
    <FioItem estado={aceso ? 'aceso' : 'normal'} className={[css.crianca, className].filter(Boolean).join(' ')} {...resto}>
      <Link to={para} className={css.criancaLink} data-abre="">
        <span className={css.criancaNome} data-nome="">
          {nome}
        </span>
        {pendencia ? <span className={css.criancaPendencia}>{pendencia}</span> : null}
        <span className={css.criancaPapel}>{papel}</span>
      </Link>
    </FioItem>
  )
}
