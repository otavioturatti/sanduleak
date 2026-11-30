// O cartão "Sobre a criança" na tela da escola (maquetes/50-escola.html). O cartão é um texto livre da família;
// o adaptador já separou as linhas "Título: texto" (src/api/adaptadores/escola.ts). Aqui só se decide a ordem:
// a linha da crise primeiro, porque é o que a professora procura com pressa, e o resto na ordem em que a família
// escreveu. Nada é inferido nem completado: linha sem título fica como veio.
import type { LinhaDoSobre } from '../../api/modelos.ts'

export interface CartaoArrumado {
  /** As linhas da crise, na ordem da família. Vazio quando a família não escreveu uma linha "...crise: ...". */
  crise: LinhaDoSobre[]
  /** As outras linhas, na ordem da família. */
  resto: LinhaDoSobre[]
}

export function arrumarCartao(linhas: readonly LinhaDoSobre[]): CartaoArrumado {
  return {
    crise: linhas.filter((linha) => linha.ehCrise),
    resto: linhas.filter((linha) => !linha.ehCrise),
  }
}
