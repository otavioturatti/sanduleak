import { useState, type HTMLAttributes, type ReactNode } from 'react'
import { Link, NavLink } from 'react-router'
import { ACOES, CONTA, NAVEGACAO } from '../textos/comuns.ts'
import { Botao, classesDoBotao } from './Botao.tsx'
import { Dialogo } from './Dialogo.tsx'
import { Ficticio } from './Folha.tsx'
import { FioItem, type EstadoDoFioItem } from './fio/Fio.tsx'
import css from './navegacao.module.css'

export interface PropsDaNav {
  childId: string
  /** Exames só aparece para quem pode ver exames (família e saúde nível tudo). */
  comExames: boolean
  /** O desenho da doca do telefone: alvo de 44 px. */
  naDoca?: boolean
  /** Força a seção atual (vitrine, testes). Sem isso, vem do endereço. */
  atual?: 'linha' | 'exames'
  className?: string
}

/** As seções da criança, sempre nesta ordem: Linha do tempo, Exames. Abas de texto; a atual leva a barra de 2 px. */
export function Nav({ childId, comExames, naDoca, atual, className }: PropsDaNav) {
  const classes = [css.nav, naDoca ? css.naDoca : null, className].filter(Boolean).join(' ')
  if (atual) {
    return (
      <nav className={classes} aria-label={NAVEGACAO.rotulo}>
        <Link to={`/c/${childId}`} aria-current={atual === 'linha' ? 'page' : undefined}>
          {NAVEGACAO.linhaDoTempo}
        </Link>
        {comExames ? (
          <Link to={`/c/${childId}/exames`} aria-current={atual === 'exames' ? 'page' : undefined}>
            {NAVEGACAO.exames}
          </Link>
        ) : null}
      </nav>
    )
  }
  return (
    <nav className={classes} aria-label={NAVEGACAO.rotulo}>
      <NavLink to={`/c/${childId}`} end>
        {NAVEGACAO.linhaDoTempo}
      </NavLink>
      {comExames ? <NavLink to={`/c/${childId}/exames`}>{NAVEGACAO.exames}</NavLink> : null}
    </nav>
  )
}

export interface PropsDaConta {
  /** Nome de quem usa. Família entra sem nome: aí a conta não mostra nome. */
  nome: string | null
  /** Quantas crianças a pessoa acompanha. "Crianças" só aparece com mais de uma. */
  quantasCriancas: number
  className?: string
}

/**
 * Quem usa e as saídas. No computador: "Só dado fictício", o nome, "Crianças" e "Sair". No telefone: "Só dado
 * fictício" e "Conta", que abre uma folha com as mesmas saídas.
 */
export function Conta({ nome, quantasCriancas, className }: PropsDaConta) {
  const [aberta, setAberta] = useState(false)
  const comCriancas = quantasCriancas > 1
  return (
    <div className={[css.conta, className].filter(Boolean).join(' ')}>
      <Ficticio />
      <span className={css.soComputador}>
        <span className={css.quem}>
          {nome ? <span className={css.nome}>{nome}</span> : null}
          <span className={css.saidas}>
            {comCriancas ? (
              <Link className={css.acaoDoTopo} to="/criancas">
                {ACOES.criancas}
              </Link>
            ) : null}
            <Link className={css.acaoDoTopo} to="/sair">
              {ACOES.sair}
            </Link>
          </span>
        </span>
      </span>
      <span className={css.soTelefone}>
        <button type="button" className={css.acaoDoTopo} aria-haspopup="dialog" onClick={() => setAberta(true)}>
          {ACOES.conta}
        </button>
        <FolhaDaConta
          aberta={aberta}
          aoFechar={() => setAberta(false)}
          nome={nome}
          quantasCriancas={quantasCriancas}
        />
      </span>
    </div>
  )
}

export interface PropsDaFolhaDaConta {
  aberta: boolean
  aoFechar: () => void
  nome: string | null
  quantasCriancas: number
}

/** A folha que "Conta" abre no telefone (maquetes/60-entrar.html, quadro conta-t). */
export function FolhaDaConta({ aberta, aoFechar, nome, quantasCriancas }: PropsDaFolhaDaConta) {
  return (
    <Dialogo
      aberto={aberta}
      aoFechar={aoFechar}
      titulo={CONTA.titulo}
      acoes={
        <Botao variante="neutro" cheio alto onClick={aoFechar}>
          {ACOES.fechar}
        </Botao>
      }
    >
      <p className={css.quemEntrou}>
        {nome ? (
          <>
            {CONTA.entrouComo} <b>{nome}</b>.
          </>
        ) : (
          CONTA.semNome
        )}
      </p>
      <nav className={css.saidasDaFolha} aria-label={CONTA.titulo}>
        {quantasCriancas > 1 ? (
          <Link to="/criancas" onClick={aoFechar}>
            <b>{ACOES.criancas}</b>
            <span>{CONTA.criancasAjuda(quantasCriancas)}</span>
          </Link>
        ) : null}
        <Link to="/sair" onClick={aoFechar}>
          <b>{ACOES.sair}</b>
          <span>{CONTA.sairAjuda}</span>
        </Link>
      </nav>
    </Dialogo>
  )
}

export interface PropsDoVoltar {
  /** Para onde volta (a linha do tempo da criança, a tela da escola). */
  para: string
  /** botao: o de contorno do computador ("Voltar à linha do tempo"). texto: o "Voltar" do telefone. */
  forma?: 'botao' | 'texto'
  children?: ReactNode
  className?: string
}

/** A saída das telas de tarefa, no lugar da navegação. */
export function Voltar({ para, forma = 'botao', children, className }: PropsDoVoltar) {
  if (forma === 'texto') {
    return (
      <Link to={para} className={[css.voltarTexto, className].filter(Boolean).join(' ')}>
        {children ?? ACOES.voltar}
      </Link>
    )
  }
  return (
    <Link to={para} className={classesDoBotao({ variante: 'contorno' }, className)}>
      {children ?? ACOES.voltarALinhaDoTempo}
    </Link>
  )
}

export interface PropsDaDoca extends HTMLAttributes<HTMLDivElement> {
  /** escuro: navegação e "Enviar documento" (seções). claro: a ação da tarefa, presa no fio. */
  tom?: 'escuro' | 'claro'
  /** Na doca clara, o ponto do fio: vazado enquanto a ação está desligada, aceso quando ela é a da vez. */
  ponto?: EstadoDoFioItem
}

/**
 * A barra presa ao pé da tela, só no telefone. No computador não aparece: a ação fica na própria tela.
 * Reserva o espaço dela no fim da página, para nada ficar escondido atrás.
 */
export function Doca({ tom = 'escuro', ponto = 'futuro', className, children, ...resto }: PropsDaDoca) {
  if (tom === 'claro') {
    return (
      <>
        <div className={css.espaco} aria-hidden="true" />
        <FioItem
          como="div"
          estado={ponto}
          fim
          x={28}
          py={38}
          antes={0}
          className={[css.doca, css.docaClara, className].filter(Boolean).join(' ')}
          {...resto}
        >
          {children}
        </FioItem>
      </>
    )
  }
  return (
    <>
      <div className={css.espaco} aria-hidden="true" />
      <div className={['escuro', css.doca, css.docaEscura, className].filter(Boolean).join(' ')} {...resto}>
        {children}
      </div>
    </>
  )
}
