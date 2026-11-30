// O que fica na memória da aba (a prévia das páginas, em endereços blob:) sai com a conta, e nunca aparece a quem não
// pode ver a página do documento (I7).
import { afterEach, describe, expect, it, vi } from 'vitest'
import { limparAoSair } from '../../api/aoSair.ts'
import { arquivoDoDocumento, esquecerDocumento, guardarComODocumento, previaParaQuemOlha, type ArquivoNoAparelho } from './noAparelho.ts'

function arquivo(nome: string, imagens: (string | null)[]): ArquivoNoAparelho {
  return { nome, tamanho: 1000, paginas: imagens.length, imagens }
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('a prévia que ficou na aba', () => {
  it('sai ao sair da conta: some do documento e as imagens são liberadas', () => {
    const liberar = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    guardarComODocumento('d1', arquivo('laudo.pdf', ['blob:p1', null, 'blob:p3']))
    guardarComODocumento('d2', arquivo('outro.pdf', ['blob:q1']))
    expect(arquivoDoDocumento('d1')?.nome).toBe('laudo.pdf')

    limparAoSair()

    expect(arquivoDoDocumento('d1')).toBeNull()
    expect(arquivoDoDocumento('d2')).toBeNull()
    expect(liberar.mock.calls.map(([endereco]) => endereco).sort()).toEqual(['blob:p1', 'blob:p3', 'blob:q1'])
  })

  it('sai quando o laudo é descartado', () => {
    const liberar = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    guardarComODocumento('d3', arquivo('laudo.pdf', ['blob:r1']))
    esquecerDocumento('d3')
    expect(arquivoDoDocumento('d3')).toBeNull()
    expect(liberar).toHaveBeenCalledWith('blob:r1')
  })

  it('só aparece a quem pode ver a página; antes do envio, o arquivo é da própria pessoa', () => {
    const local = arquivo('laudo.pdf', ['blob:p1'])
    expect(previaParaQuemOlha(local, null, false)).toBe(local)
    expect(previaParaQuemOlha(local, 'd1', true)).toBe(local)
    expect(previaParaQuemOlha(local, 'd1', false)).toBeNull()
    expect(previaParaQuemOlha(null, 'd1', true)).toBeNull()
  })
})
