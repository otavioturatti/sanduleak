import type { Observacao } from '../../api/modelos.ts'
import { Folha } from '../../ui/index.ts'
import css from './escola.module.css'
import { diaDaObservacao } from './quando.ts'
import { comMaiuscula } from '../../dominio/formatar.ts'

export interface PropsDaNota {
  observacao: Observacao
  /** A que acabou de ser guardada: borda Petróleo forte. */
  nova?: boolean
  /** Sem o dia no cabeçalho (a lista inteira do computador põe a data ao lado do fio). */
  semDia?: boolean
  className?: string
}

/**
 * Uma observação que esta conta escreveu: tema, dia e texto. Sem autor: a lista só traz as da própria conta.
 * O tema é h3: a nota fica sempre dentro de uma seção com h2. Recebe o foco quando alguém pede para vê-la.
 */
export function Nota({ observacao, nova, semDia, className }: PropsDaNota) {
  return (
    <Folha
      como="article"
      nova={nova}
      id={`observacao-${observacao.id}`}
      tabIndex={-1}
      className={[css.nota, className].filter(Boolean).join(' ')}
    >
      <header className={css.notaCab}>
        <h3 className={css.notaTema}>{comMaiuscula(observacao.tema)}</h3>
        {semDia ? null : <span className={css.notaQuando}>{diaDaObservacao(observacao.criadaEm)}</span>}
      </header>
      <p className={css.notaTexto}>{observacao.texto}</p>
    </Folha>
  )
}
