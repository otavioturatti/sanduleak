// O arranjo de enviar e conferir (maquetes/07-o-fio.html, conferir-c e conferir-t): no computador, o papel no visor à
// esquerda e a coluna à direita, com o fio descendo entre os dois; no telefone, o papel de lado a lado no alto do fio
// e a ação da tarefa na doca. A tela diz o topo (o documento) e o que vai no fio; o arranjo põe cada coisa no lugar.
import { useRef, type ReactNode } from 'react'
import { useArranjo } from '../../estilo/arranjo.ts'
import { useRolaPorDentro } from '../../estilo/rolagem.ts'
import { useAjustarTopo, useFioDaColuna } from '../../moldura/topoDaCasa.ts'
import comum from '../../estilo/comum.module.css'
import { Fio, FioItem } from '../../ui/index.ts'
import css from './enviar.module.css'

/** O fio da coluna fica 36 px à esquerda dela, no meio do vão entre o papel e a coluna. */
export const FIO_NA_COLUNA = -36

export interface TopoDaTarefa {
  /** A linha de contexto no computador ("Laudo de exames, Laboratório Quelvara, coleta em 19/03/2024"). */
  apoio: string
  /** Mais uma linha, só no computador ("2 páginas, 23 valores lidos"). */
  apoio2?: string
  /** No telefone cabe uma linha curta ("Laudo Quelvara, 19/03/2024"). */
  apoioTelefone?: string
}

export interface PropsDoArranjo {
  topo: TopoDaTarefa
  /** O h2 da tela. */
  titulo: ReactNode
  apoio?: ReactNode
  /** Computador: o que fica à esquerda (o visor do papel, ou o quadro de soltar o arquivo). */
  lado?: ReactNode
  /**
   * Telefone: o papel no alto do fio, antes ou depois do título. `preso`: fica no alto ao rolar a lista. `altura`: a
   * janela baixa (conferir: o papel e a lista juntos) ou alta (ver antes de enviar). O visor ocupa a janela inteira, e
   * na tela cheia ocupa a tela.
   */
  papel?: { visor: ReactNode; onde: 'antes' | 'depois'; preso?: boolean; altura?: 'baixa' | 'alta' }
  /** Telefone: o título só para o leitor de tela (a conferência começa pelo papel). */
  tituloSoLeitor?: boolean
  /** Os itens do fio (FioItem). */
  children: ReactNode
  /** Depois da lista: a nota, "Pode sair desta tela". */
  depois?: ReactNode
  /** Telefone: a ação da tarefa, presa ao pé (Doca clara). O fio desce até ela. */
  doca?: ReactNode
  /** Espaço entre os itens no telefone (a conferência é mais justa). */
  entreNoTelefone?: number
}

export function Arranjo({ topo, titulo, apoio, lado, papel, tituloSoLeitor, children, depois, doca, entreNoTelefone = 12 }: PropsDoArranjo) {
  const telefone = useArranjo() === 'telefone'
  const { coluna, x } = useFioDaColuna<HTMLDivElement>(!telefone, FIO_NA_COLUNA)
  const rolagem = useRef<HTMLDivElement | null>(null)
  const rola = useRolaPorDentro(rolagem, !telefone)
  useAjustarTopo({
    apoio: telefone ? (topo.apoioTelefone ?? topo.apoio) : topo.apoio,
    apoio2: telefone ? undefined : topo.apoio2,
    xDoFio: telefone ? undefined : x,
    naJanela: !telefone,
  })

  if (!telefone) {
    return (
      <div className={css.tela}>
        <div className={css.lado}>{lado}</div>
        <div className={css.coluna} ref={coluna}>
          <div className={css.cabecaDaColuna}>
            <h2 className={css.titulo}>{titulo}</h2>
            {apoio ? <p className={css.apoio}>{apoio}</p> : null}
          </div>
          {/* Rolando por dentro, a ação do fim (o item com a classe pe) fica presa no pé, separada por um fio de 1 px */}
          <div
            ref={rolagem}
            className={[css.rolagem, rola ? css.rola : null].filter(Boolean).join(' ')}
            {...(rola ? { tabIndex: 0, role: 'region', 'aria-label': typeof titulo === 'string' ? titulo : 'O que fazer com o laudo' } : {})}
          >
            <Fio x={FIO_NA_COLUNA} py={37} entre={16}>
              {children}
            </Fio>
            {depois}
          </div>
        </div>
      </div>
    )
  }

  const cabeca = tituloSoLeitor ? null : (
    <FioItem key="titulo" estado="semPonto" py={15} className={css.cabeca}>
      <h2 className={css.titulo}>{titulo}</h2>
      {apoio ? <p className={css.apoio}>{apoio}</p> : null}
    </FioItem>
  )
  const folhaDoPapel = papel ? (
    <FioItem key="papel" estado="semPonto" className={[css.lupa, papel.preso ? css.preso : null].filter(Boolean).join(' ')}>
      <div className={papel.altura === 'alta' ? css.visorAlto : css.visorBaixo}>{papel.visor}</div>
    </FioItem>
  ) : null
  return (
    <>
      <div className={[css.telefone, doca ? css.comDoca : null].filter(Boolean).join(' ')}>
        {tituloSoLeitor ? <h2 className={comum.soLeitor}>{titulo}</h2> : null}
        <Fio x={28} py={27} entre={entreNoTelefone} className={css.listaDoTelefone}>
          {papel?.onde === 'antes' ? folhaDoPapel : null}
          {cabeca}
          {papel?.onde === 'depois' ? folhaDoPapel : null}
          {children}
          {/* O fio segue do último item até a doca, sem somar o vão de um item (o pé da página fica a 16 px da doca) */}
          {doca ? <FioItem key="ate-a-doca" estado="semPonto" py={0} antes={0} depois={480} className={css.ateADoca} aria-hidden="true" /> : null}
        </Fio>
        {depois}
      </div>
      {doca}
    </>
  )
}
