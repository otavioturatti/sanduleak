import { describe, expect, it } from 'vitest'
import { EXAMES_NA_COLUNA, primeirosExames } from './Coluna'

const exame = (id: string, valores: number) => ({ id, coletas: valores, pontos: null })

describe('exames na coluna da linha do tempo', () => {
  it('mostra no máximo o que cabe sem esticar a página', () => {
    const muitos = Array.from({ length: 14 }, (_, i) => exame(`e${i}`, 1))
    expect(primeirosExames(muitos)).toHaveLength(EXAMES_NA_COLUNA)
  })

  it('põe antes quem já tem gráfico, sem mudar a ordem dentro de cada grupo', () => {
    const lista = [exame('a', 1), exame('b', 3), exame('c', 1), exame('d', 2)]
    expect(primeirosExames(lista).map((e) => e.id)).toEqual(['b', 'd', 'a', 'c'])
  })
})
