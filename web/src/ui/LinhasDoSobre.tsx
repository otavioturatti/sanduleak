// O texto do cartão "Sobre a criança", como a família escreveu. A linha do tempo, a prévia de quem escreve e a tela
// da escola mostram as mesmas linhas, já separadas pelo adaptador ("Título: texto"); cada tela só escolhe a letra.
import type { LinhaDoSobre } from '../api/modelos.ts'
import { comMaiuscula } from '../dominio/formatar.ts'

/** Um trecho do cartão: linhas com título seguidas viram uma lista; linha sem título, um parágrafo. */
export type TrechoDoSobre = { tipo: 'lista'; linhas: LinhaDoSobre[] } | { tipo: 'texto'; linha: LinhaDoSobre }

/** Os trechos do cartão, na ordem em que a família escreveu. Nada é inferido nem completado. */
export function trechosDoSobre(linhas: readonly LinhaDoSobre[]): TrechoDoSobre[] {
  const trechos: TrechoDoSobre[] = []
  for (const linha of linhas) {
    if (linha.titulo === null) {
      trechos.push({ tipo: 'texto', linha })
      continue
    }
    const ultimo = trechos[trechos.length - 1]
    if (ultimo?.tipo === 'lista') ultimo.linhas.push(linha)
    else trechos.push({ tipo: 'lista', linhas: [linha] })
  }
  return trechos
}

export interface PropsDasLinhasDoSobre {
  linhas: readonly LinhaDoSobre[]
  className?: string
  /** A classe do parágrafo de uma linha sem título. */
  classeDoTexto?: string
}

/**
 * As linhas do cartão: o título de cada uma em cima (`dt`) e o texto embaixo (`dd`), que começa em maiúscula como
 * frase solta (a família costuma seguir em minúscula depois dos dois-pontos); linha sem título fica como parágrafo.
 */
export function LinhasDoSobre({ linhas, className, classeDoTexto }: PropsDasLinhasDoSobre) {
  return (
    <div className={className}>
      {trechosDoSobre(linhas).map((trecho, i) =>
        trecho.tipo === 'texto' ? (
          <p key={i} className={classeDoTexto}>
            {trecho.linha.texto}
          </p>
        ) : (
          <dl key={i}>
            {trecho.linhas.map((linha, j) => (
              <div key={j}>
                <dt>{linha.titulo}</dt>
                <dd>{comMaiuscula(linha.texto)}</dd>
              </div>
            ))}
          </dl>
        ),
      )}
    </div>
  )
}
