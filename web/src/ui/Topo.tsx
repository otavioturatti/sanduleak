import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { useMenosMovimento } from '../estilo/movimento.ts'
import { Ceu } from './Ceu.tsx'
import { Ficticio } from './Folha.tsx'
import { PalavraDaMarca, Pipa } from './Marca.tsx'
import { Voltar } from './Navegacao.tsx'
import css from './topo.module.css'

/**
 * grande: a casa da criança (linha do tempo, escola); encolhe para o curto quando a pessoa rola.
 * secao: Exames. tarefa: enviar, laudo, registro, sobre, observação.
 */
export type TipoDoTopo = 'grande' | 'secao' | 'tarefa'

export interface PropsDoTopo {
  tipo: TipoDoTopo
  /** O nome da criança: o h1 da página (a tela começa no h2). */
  nome: string
  /** No telefone, nas telas de tarefa: o primeiro nome. */
  nomeCurto?: string
  /** Linha de apoio: a idade (grande), "Exames. Só valores conferidos" (seção), o documento (tarefa). */
  apoio?: ReactNode
  /** Mais uma linha, só no computador, nas telas de tarefa ("2 páginas, 23 valores lidos"). */
  apoio2?: ReactNode
  /** A navegação (Nav). Grande e seção, só no computador: no telefone ela fica na doca. */
  nav?: ReactNode
  /** Quem usa e as saídas (Conta). Grande e seção; numa tarefa, no lugar do "Só dado fictício". */
  conta?: ReactNode
  /** "Enviar documento", embaixo do nome no topo grande (no telefone ele fica na doca). */
  acao?: ReactNode
  /** No topo encolhido, ao lado da idade: o que espera quem olha ("2 laudos esperam você conferir"). */
  aviso?: ReactNode
  /** Topo grande encolhido: a linha embaixo do nome, no lugar do apoio ("9 anos", "Página da escola"). */
  apoioEncolhido?: ReactNode
  /** Topo grande, computador: a frase à esquerda da constelação ("Clique num grupo para ver só o que ele enviou."). */
  dica?: ReactNode
  /** A constelação (Constelacao), à direita no topo grande. */
  constelacao?: ReactNode
  /** Numa tela de tarefa: para onde "Voltar" leva e o texto do botão do computador. */
  voltar?: { para: string; texto?: string }
  /** No computador, a vertical do fio da tela, onde cai a ponta da pipa (tarefa: 736; seção: 72). */
  xDoFio?: number
  /** O topo grande encolhe ao rolar. Padrão: sim. */
  encolhe?: boolean
}

/** O topo escuro com o céu. Marca a ponta da pipa para o fio de entrada sair dela. */
export function Topo(props: PropsDoTopo) {
  const { tipo, encolhe = true } = props
  const sentinela = useRef<HTMLDivElement | null>(null)
  const [rolado, setRolado] = useState(false)
  const menosMovimento = useMenosMovimento()
  const grande = tipo === 'grande'

  useEffect(() => {
    const no = sentinela.current
    if (!grande || !encolhe || !no || typeof IntersectionObserver === 'undefined') return
    // Encolhe quando o topo grande sai inteiro da tela: aí o curto aparece sem pular a lista.
    const observador = new IntersectionObserver(([entrada]) => {
      if (entrada) setRolado(!entrada.isIntersecting && entrada.boundingClientRect.top < 0)
    })
    observador.observe(no)
    return () => observador.disconnect()
  }, [grande, encolhe])

  if (grande) {
    // A altura do lugar (176, ou 152 na janela baixa do computador) vem do CSS: o topo encolhido sai do fluxo.
    return (
      <div className={css.lugar}>
        <ConteudoDoTopo {...props} rolado={rolado} anda={!rolado} emFoco={!menosMovimento} />
        <div ref={sentinela} className={css.sentinela} aria-hidden="true" />
      </div>
    )
  }
  return <ConteudoDoTopo {...props} rolado={false} anda={false} emFoco={false} />
}

function ConteudoDoTopo({
  tipo,
  nome,
  nomeCurto,
  apoio,
  apoio2,
  nav,
  conta,
  acao,
  aviso,
  apoioEncolhido,
  dica,
  constelacao,
  voltar,
  xDoFio,
  rolado,
  anda,
  emFoco,
}: PropsDoTopo & { rolado: boolean; anda: boolean; emFoco: boolean }) {
  const grande = tipo === 'grande'
  const classes = [
    css.topo,
    css[tipo],
    rolado ? css.rolado : null,
    grande && !apoio && !acao ? css.semApoio : null,
    grande && !acao ? css.semAcao : null,
    tipo === 'tarefa' && !apoio2 ? css.umaLinha : null,
  ]
    .filter(Boolean)
    .join(' ')
  const estilo = xDoFio === undefined ? undefined : ({ '--x-fio-computador': `${xDoFio}px` } as CSSProperties)

  return (
    <Ceu como="header" anda={anda} className={classes} style={estilo} data-topo="" data-rolado={rolado ? 'true' : 'false'}>
      {/* O céu vai de ponta a ponta; o que está nele fica no quadro de 1440 px, centrado (estilo/tokens.css). */}
      <div className={css.quadro} data-quadro="">
        {grande ? <PalavraDaMarca className={css.palavra} /> : null}

        {tipo === 'tarefa' && voltar ? (
          <>
            <Voltar para={voltar.para} className={css.voltar}>
              {voltar.texto}
            </Voltar>
            <Voltar para={voltar.para} forma="texto" className={css.voltarTexto} />
          </>
        ) : null}

        <Pipa pontaDoFio className={css.pipa} />

        {grande ? (
          <div className={css.nomeEApoio}>
            <h1 className={[css.nome, emFoco ? css.emFoco : null].filter(Boolean).join(' ')}>
              {nomeCurto ? (
                <>
                  <span className={css.nomeLongo}>{nome}</span>
                  <span className={css.nomeCurto}>{nomeCurto}</span>
                </>
              ) : (
                nome
              )}
            </h1>{' '}
            {apoio || aviso || apoioEncolhido ? (
              <p className={css.apoio}>
                {apoio ? <span className={css.idade}>{apoio}</span> : null}
                {apoioEncolhido ? <span className={css.apoioEncolhido}>{apoioEncolhido}</span> : null}
                {aviso ? <span className={css.avisoRolado}>{aviso}</span> : null}
              </p>
            ) : null}
          </div>
        ) : (
          <>
            <h1 className={css.nome}>
              {nomeCurto ? (
                <>
                  <span className={css.soComputador}>{nome}</span>
                  <span className={css.soTelefone}>{nomeCurto}</span>
                </>
              ) : (
                nome
              )}
            </h1>
            {apoio || apoio2 ? (
              <p className={css.apoio}>
                {apoio}
                {apoio2 ? (
                  <span className={css.soComputador}>
                    <br />
                    {apoio2}
                  </span>
                ) : null}
              </p>
            ) : null}
          </>
        )}

        {grande ? (
          <div className={css.cima}>
            {nav ? <div className={css.navegacao}>{nav}</div> : null}
            {conta ? <div className={css.conta}>{conta}</div> : null}
          </div>
        ) : null}
        {grande && acao ? <div className={css.acao}>{acao}</div> : null}
        {grande && dica ? (
          <p className={css.dica} aria-hidden="true">
            {dica}
          </p>
        ) : null}
        {grande && constelacao ? <div className={css.constelacao}>{constelacao}</div> : null}

        {tipo === 'secao' ? (
          <div className={css.direita}>
            {nav ? <div className={css.soComputador}>{nav}</div> : null}
            {conta}
          </div>
        ) : null}
        {tipo === 'tarefa' ? conta ? <div className={css.direita}>{conta}</div> : <Ficticio className={css.ficticio} /> : null}
      </div>
    </Ceu>
  )
}
