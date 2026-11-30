import type { CSSProperties, ReactNode } from 'react'
import type { EstadoDaEstrela, Grupo } from '../api/modelos.ts'
import { ESTRELA, GRUPOS } from '../textos/comuns.ts'
import css from './constelacao.module.css'
import { classeDaEstrela } from './Marca.tsx'
import { SoLeitor } from './SoLeitor.tsx'

const ORDEM: readonly Grupo[] = ['familia', 'saude', 'escola']

/** A geometria de maquetes/07-o-fio.html: as estrelas, as linhas entre elas e o lugar dos rótulos. */
const GEOMETRIA = {
  caixa: {
    largura: 440,
    altura: 200,
    linhas: [
      [62.4, 91.3, 191.4, 41.2],
      [228.9, 40.5, 348.8, 81.3],
    ],
    estrelas: { familia: [14, 74, 52], saude: [190, 14, 40], escola: [342, 54, 76] },
    rotulos: { familia: [-40, 134, 160], saude: [150, 62, 120], escola: [320, 138, 120] },
  },
  linha: {
    largura: 282,
    altura: 64,
    linhas: [
      [28.9, 22.2, 113.1, 11.6],
      [139.9, 11.5, 219.1, 20],
    ],
    estrelas: { familia: [1, 11, 26], saude: [116, 0, 20], escola: [220, 4, 36] },
    rotulos: { familia: [-26, 42, 80], saude: [86, 42, 80], escola: [198, 42, 80] },
  },
} as const

/** Na caixa reduzida (topo grande), os rótulos maiores pedem mais largura (maquetes/07-o-fio.html, 28/11). */
const ROTULOS_DA_REDUZIDA = { familia: [-60, 134, 200], saude: [130, 62, 160], escola: [240, 134, 280] } as const

export interface FiltroDaConstelacao {
  escolhido: Grupo | null
  /** Escolher o mesmo grupo de novo tira o filtro. */
  aoEscolher: (grupo: Grupo | null) => void
}

export interface PropsDaConstelacao {
  estrelas: Record<Grupo, EstadoDaEstrela>
  /**
   * Embaixo do nome do grupo: quem cuida ("Você e Taíssa"). Grupo que não vier fica só com o nome (o estado vai
   * para o leitor de tela). Sem `quem`, o estado em texto embaixo de cada grupo.
   * Na linha do telefone só aparece se vier, ao lado do nome ("Escola, você").
   */
  quem?: Partial<Record<Grupo, ReactNode>>
  /** caixa: a do computador (440 x 200). linha: a do telefone (282 x 64), só com os nomes. */
  forma?: 'caixa' | 'linha'
  /** A caixa a 0,7, com os rótulos maiores para chegarem a 13 px (topo grande do computador). */
  reduzida?: boolean
  /** As estrelas nascem uma a uma e depois respiram (entrada, onde a constelação é o desenho principal). */
  viva?: boolean
  /** Os rótulos viram botões que filtram a lista pelo grupo. */
  filtro?: FiltroDaConstelacao
  rotulo?: string
  className?: string
  style?: CSSProperties
}

function textoDoEstado(estado: EstadoDaEstrela): string {
  if (estado === 'acesa') return ESTRELA.voce
  if (estado === 'presente') return ESTRELA.presente
  return ESTRELA.apagada
}

export function Constelacao({
  estrelas,
  quem,
  forma = 'caixa',
  reduzida,
  viva,
  filtro,
  rotulo = 'Quem cuida',
  className,
  style,
}: PropsDaConstelacao) {
  const g = GEOMETRIA[forma]
  const classes = [css.cons, forma === 'linha' ? css.linha : null, reduzida ? css.reduzida : null, viva ? css.viva : null, className]
    .filter(Boolean)
    .join(' ')
  return (
    <div className={classes} style={style} role="group" aria-label={rotulo}>
      <svg className={css.desenho} width={g.largura} height={g.altura} viewBox={`0 0 ${g.largura} ${g.altura}`} aria-hidden="true">
        {g.linhas.map(([x1, y1, x2, y2]) => (
          <line key={`${x1}-${y1}`} x1={x1} y1={y1} x2={x2} y2={y2} />
        ))}
      </svg>
      {ORDEM.map((grupo) => {
        const [esquerda, alto, altura] = g.estrelas[grupo]
        const estado = estrelas[grupo]
        return (
          <span
            key={grupo}
            aria-hidden="true"
            className={[classeDaEstrela, css.estrela, estado === 'acesa' ? css.acesa : null, estado === 'apagada' ? css.apagada : null]
              .filter(Boolean)
              .join(' ')}
            style={{ left: esquerda, top: alto, height: altura }}
          />
        )
      })}
      {ORDEM.map((grupo) => {
        const [esquerda, alto, largura] = forma === 'caixa' && reduzida ? ROTULOS_DA_REDUZIDA[grupo] : g.rotulos[grupo]
        const estado = estrelas[grupo]
        const embaixo = quem ? quem[grupo] : textoDoEstado(estado)
        const classe = [css.rotulo, estado === 'acesa' ? css.rotuloAceso : null].filter(Boolean).join(' ')
        const posicao = { left: esquerda, top: alto, width: largura }
        // No telefone cabe só o nome, numa linha: o estado vai para o leitor de tela, a não ser que a tela peça
        // para mostrar ("Escola, você", na tela da escola). Sem texto embaixo, o leitor de tela ouve o estado.
        const visivel = forma === 'linha' ? quem?.[grupo] : embaixo
        const conteudo = (
          <>
            <span className={css.nome}>{GRUPOS[grupo]}</span>
            {visivel ? (
              forma === 'linha' ? (
                <span>, {visivel}</span>
              ) : (
                <span className={css.quem}>{visivel}</span>
              )
            ) : (
              <SoLeitor>, {embaixo ?? textoDoEstado(estado)}</SoLeitor>
            )}
          </>
        )
        if (filtro) {
          const escolhido = filtro.escolhido === grupo
          // A estrela é o alvo mais visível do grupo: a área do botão cobre a estrela também (sem desenho, no
          // ::before), e clicar nela filtra como clicar no nome. A estrela não muda: acesa é de quem usa.
          const [estrelaX, estrelaY, estrelaAltura] = g.estrelas[grupo]
          const alvoDaEstrela = {
            '--estrela-x': `${estrelaX - esquerda}px`,
            '--estrela-y': `${estrelaY - alto}px`,
            '--estrela-altura': `${estrelaAltura}px`,
          } as CSSProperties
          return (
            <button
              key={grupo}
              type="button"
              className={classe}
              style={{ ...posicao, ...alvoDaEstrela }}
              aria-pressed={escolhido}
              onClick={() => filtro.aoEscolher(escolhido ? null : grupo)}
            >
              {conteudo}
            </button>
          )
        }
        return (
          <p key={grupo} className={classe} style={posicao}>
            {conteudo}
          </p>
        )
      })}
    </div>
  )
}
