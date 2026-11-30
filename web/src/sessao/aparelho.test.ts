import { beforeEach, describe, expect, it } from 'vitest'
import { FORMATO } from '../../contrato/codigos.ts'
import { esquecerAparelhoDaMemoria, idDoAparelho, type Armazenamento } from './aparelho.ts'

function caixa(inicial: Record<string, string> = {}): Armazenamento & { dados: Record<string, string> } {
  const dados = { ...inicial }
  return {
    dados,
    getItem: (chave) => dados[chave] ?? null,
    setItem: (chave, valor) => {
      dados[chave] = valor
    },
  }
}

beforeEach(() => esquecerAparelhoDaMemoria())

describe('idDoAparelho', () => {
  it('cria um identificador no formato que o back aceita e guarda', () => {
    const onde = caixa()
    const id = idDoAparelho(onde)
    expect(id).toMatch(FORMATO.deviceId)
    expect(id).toHaveLength(32)
    expect(onde.dados.sdlk_aparelho).toBe(id)
  })

  it('devolve sempre o mesmo depois de criado', () => {
    const onde = caixa()
    expect(idDoAparelho(onde)).toBe(idDoAparelho(onde))
  })

  it('aproveita o que já estava guardado', () => {
    expect(idDoAparelho(caixa({ sdlk_aparelho: 'aparelho-da-sala_01' }))).toBe('aparelho-da-sala_01')
  })

  it('troca valor guardado fora do formato', () => {
    const onde = caixa({ sdlk_aparelho: 'tem espaço e é inválido' })
    const id = idDoAparelho(onde)
    expect(id).toMatch(FORMATO.deviceId)
    expect(onde.dados.sdlk_aparelho).toBe(id)
  })

  it('segue na memória quando o navegador não deixa ler nem gravar', () => {
    const bloqueado: Armazenamento = {
      getItem: () => {
        throw new Error('bloqueado')
      },
      setItem: () => {
        throw new Error('bloqueado')
      },
    }
    const id = idDoAparelho(bloqueado)
    expect(id).toMatch(FORMATO.deviceId)
    expect(idDoAparelho(bloqueado)).toBe(id)
  })

  it('não repete identificador entre navegadores', () => {
    const a = idDoAparelho(caixa())
    esquecerAparelhoDaMemoria()
    const b = idDoAparelho(caixa())
    expect(a).not.toBe(b)
  })
})
