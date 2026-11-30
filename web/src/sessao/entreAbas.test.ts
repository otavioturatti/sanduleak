// O aviso entre as abas: a própria aba não ouve o que ela mesma contou (achado 14 da revisão de 29/11), e ouve o que
// outra aba conta. No Node, objetos de BroadcastChannel com o mesmo nome fazem o papel das outras abas.
import { afterEach, describe, expect, it } from 'vitest'
import { avisarOutrasAbas, fecharCanalDaAba, ouvirOutrasAbas, type AvisoEntreAbas } from './entreAbas.ts'

const CANAL = 'sdlk_sessao'

function esperarAsMensagens(): Promise<void> {
  return new Promise((pronto) => setTimeout(pronto, 50))
}

describe('o aviso entre as abas', () => {
  afterEach(() => {
    fecharCanalDaAba()
  })

  it('a aba que conta "saiu" não ouve o próprio aviso; a outra ouve', async () => {
    const ouvidos: AvisoEntreAbas[] = []
    const pararDeOuvir = ouvirOutrasAbas((aviso) => ouvidos.push(aviso))
    const outraAba = new BroadcastChannel(CANAL)
    const daOutra: unknown[] = []
    outraAba.onmessage = (evento: MessageEvent<unknown>) => daOutra.push(evento.data)

    avisarOutrasAbas('saiu')
    await esperarAsMensagens()
    expect(ouvidos).toEqual([])
    expect(daOutra).toEqual(['saiu'])

    outraAba.postMessage('entrou')
    outraAba.postMessage('qualquer outra coisa')
    await esperarAsMensagens()
    expect(ouvidos).toEqual(['entrou'])

    pararDeOuvir()
    outraAba.postMessage('saiu')
    await esperarAsMensagens()
    expect(ouvidos).toEqual(['entrou'])
    outraAba.close()
  })
})
