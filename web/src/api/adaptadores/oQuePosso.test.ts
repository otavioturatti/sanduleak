import { describe, expect, it } from 'vitest'
import { oQuePosso } from './comum'

// A escola tem uma tela só. Se um dia a matriz do back mudar, este teste segura a regra do produto:
// a conta de escola não chega à linha do tempo, aos exames nem ao envio.
describe('o que cada perfil pode', () => {
  it('a escola só vê a tela dela', () => {
    const pode = oQuePosso('escola')
    expect(pode.verLinhaDoTempo).toBe(false)
    expect(pode.verExames).toBe(false)
    expect(pode.enviarDocumento).toBe(false)
    expect(pode.verEscola).toBe(true)
    expect(pode.escreverObservacao).toBe(true)
  })

  it('a médica de nível tudo vê a linha do tempo e os exames', () => {
    const pode = oQuePosso('profissional_tudo')
    expect(pode.verLinhaDoTempo).toBe(true)
    expect(pode.verExames).toBe(true)
  })

  it('o nível essencial vê a linha do tempo, mas não os exames', () => {
    const pode = oQuePosso('profissional_essencial')
    expect(pode.verLinhaDoTempo).toBe(true)
    expect(pode.verExames).toBe(false)
  })
})
