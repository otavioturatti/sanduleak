// @vitest-environment jsdom
// O que a linguagem de interação decide nas peças e dá para provar sem navegador: o botão andando avisa o leitor de tela
// sem parecer desligado, o pulso do ponto aceso toca uma vez, a nota do campo cai numa região que já existia, a
// estrela do filtro faz parte do botão e o diálogo devolve o foco a quem abriu.
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Botao } from './Botao.tsx'
import { Campo } from './Campo.tsx'
import { Constelacao } from './Constelacao.tsx'
import { Dialogo } from './Dialogo.tsx'
import { Fio, FioItem } from './fio/Fio.tsx'
import { CriancaNoFio } from './Pecas.tsx'

afterEach(cleanup)

describe('Botao andando', () => {
  it('avisa o leitor de tela e não aceita outro clique, mesmo quando quem chama manda aria-disabled', () => {
    const aoClicar = vi.fn()
    render(
      <Botao carregando textoCarregando="Guardando" aria-disabled={false} onClick={aoClicar}>
        Guardar
      </Botao>,
    )
    const botao = screen.getByRole('button', { name: 'Guardando' })
    expect(botao.getAttribute('aria-disabled')).toBe('true')
    expect(botao.getAttribute('aria-busy')).toBe('true')
    // Não usa disabled: continua com o foco
    expect(botao.hasAttribute('disabled')).toBe(false)
    fireEvent.click(botao)
    expect(aoClicar).not.toHaveBeenCalled()
  })

  it('parado, guarda o aria-disabled de quem chama', () => {
    render(<Botao aria-disabled>Confirmar laudo</Botao>)
    expect(screen.getByRole('button', { name: 'Confirmar laudo' }).getAttribute('aria-disabled')).toBe('true')
  })
})

/**
 * O jsdom não tem AnimationEvent: o evento vem montado à mão, com o pseudoElement que o navegador manda. Sem
 * AnimationEvent na janela, o React ouve o nome antigo (webkitAnimationEnd); no navegador, animationend.
 */
function terminarAnimacao(alvo: Element, pseudoElement: string): void {
  const nome = 'AnimationEvent' in window ? 'animationend' : 'webkitAnimationEnd'
  const evento = new Event(nome, { bubbles: true })
  Object.defineProperty(evento, 'pseudoElement', { value: pseudoElement })
  act(() => {
    alvo.dispatchEvent(evento)
  })
}

describe('pulso do ponto aceso', () => {
  it('toca uma vez por ponto: terminado, o ponto fica marcado mesmo quando a lista muda', () => {
    function Lista({ outro }: { outro: boolean }) {
      return (
        <Fio x={0}>
          <FioItem key="vez" estado="aceso" data-testid="vez">
            A vez
          </FioItem>
          {outro ? <FioItem key="outro">Outro</FioItem> : null}
        </Fio>
      )
    }
    const { rerender } = render(<Lista outro={false} />)
    const ponto = screen.getByTestId('vez').querySelector('span[aria-hidden="true"]')
    if (!ponto) throw new Error('sem ponto')
    expect(ponto.hasAttribute('data-pulsou')).toBe(false)
    // O fim de uma animação do próprio ponto (o fecho) não conta: só a do pulso, no ::after
    terminarAnimacao(ponto, '')
    expect(ponto.hasAttribute('data-pulsou')).toBe(false)
    terminarAnimacao(ponto, '::after')
    expect(ponto.hasAttribute('data-pulsou')).toBe(true)
    rerender(<Lista outro />)
    expect(screen.getByTestId('vez').querySelector('span[aria-hidden="true"]')?.hasAttribute('data-pulsou')).toBe(true)
  })
})

describe('nota do campo', () => {
  it('cai numa região de status que já estava na página', () => {
    function ComNota() {
      const [valor, setValor] = useState('')
      return (
        <Campo
          rotulo="Valor que está no laudo"
          valor={valor}
          aoMudar={setValor}
          nota={valor ? <>Será guardado como {valor}</> : undefined}
        />
      )
    }
    render(<ComNota />)
    const regiao = screen.getByRole('status')
    expect(regiao.textContent).toBe('')
    fireEvent.change(screen.getByLabelText('Valor que está no laudo'), { target: { value: '323' } })
    expect(screen.getByRole('status')).toBe(regiao)
    expect(regiao.textContent).toBe('Será guardado como 323')
    expect(screen.getByLabelText('Valor que está no laudo').getAttribute('aria-describedby')).toContain(regiao.firstElementChild?.id ?? 'sem id')
  })
})

describe('constelação que filtra', () => {
  it('a área do botão de cada grupo leva a posição da estrela dele', () => {
    const aoEscolher = vi.fn()
    render(
      <Constelacao
        estrelas={{ familia: 'presente', saude: 'acesa', escola: 'apagada' }}
        filtro={{ escolhido: null, aoEscolher }}
      />,
    )
    const saude = screen.getByRole('button', { name: /Saúde/ })
    // Estrela da saúde em (190, 14), 40 de altura; rótulo em (150, 62): a estrela fica 40 à direita e 48 acima
    expect(saude.style.getPropertyValue('--estrela-x')).toBe('40px')
    expect(saude.style.getPropertyValue('--estrela-y')).toBe('-48px')
    expect(saude.style.getPropertyValue('--estrela-altura')).toBe('40px')
    fireEvent.click(saude)
    expect(aoEscolher).toHaveBeenCalledWith('saude')
  })
})

describe('criança no fio', () => {
  it('é uma linha que abre: o link marca data-abre e o nome, data-nome', () => {
    render(
      <MemoryRouter>
        <Fio x={0}>
          <CriancaNoFio nome="Benício Pedrassi Ervedal" para="/c/1" papel="Saúde, nível tudo" />
        </Fio>
      </MemoryRouter>,
    )
    const link = screen.getByRole('link', { name: /Benício/ })
    expect(link.hasAttribute('data-abre')).toBe(true)
    expect(link.querySelector('[data-nome]')?.textContent).toBe('Benício Pedrassi Ervedal')
  })
})

describe('diálogo', () => {
  it('ao fechar, devolve o foco a quem abriu; se quem abriu sumiu, ao conteúdo da página', () => {
    // O jsdom não tem showModal nem desenho: a peça cai no atributo open, e o "na tela" vem daqui.
    const caixas = vi.spyOn(HTMLElement.prototype, 'getClientRects').mockImplementation(function (this: HTMLElement) {
      return (this.isConnected ? [{}] : []) as unknown as DOMRectList
    })
    function Tela({ comBotao }: { comBotao: boolean }) {
      const [aberto, setAberto] = useState(false)
      return (
        <main id="conteudo">
          {comBotao ? <button onClick={() => setAberto(true)}>Abrir</button> : null}
          <button onClick={() => setAberto(false)}>Fechar por fora</button>
          <Dialogo aberto={aberto} aoFechar={() => setAberto(false)} titulo="Baixar o laudo">
            <p>Texto</p>
          </Dialogo>
        </main>
      )
    }
    const { rerender } = render(<Tela comBotao />)
    const abrir = screen.getByRole('button', { name: 'Abrir' })
    abrir.focus()
    fireEvent.click(abrir)
    const dialogo = document.querySelector('dialog')
    if (!dialogo) throw new Error('sem diálogo')
    expect(dialogo.hasAttribute('open')).toBe(true)
    // Fechar: a peça chama close() quando existe; no jsdom, o evento close vem de quem fecha.
    act(() => {
      fireEvent.click(screen.getByRole('button', { name: 'Fechar por fora', hidden: true }))
    })
    act(() => {
      dialogo.dispatchEvent(new Event('close'))
    })
    expect(document.activeElement).toBe(abrir)

    // Agora quem abriu some da tela enquanto o diálogo está aberto
    abrir.focus()
    fireEvent.click(abrir)
    rerender(<Tela comBotao={false} />)
    act(() => {
      dialogo.dispatchEvent(new Event('close'))
    })
    expect(document.activeElement).toBe(document.getElementById('conteudo'))
    caixas.mockRestore()
  })
})
