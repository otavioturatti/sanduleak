// @vitest-environment jsdom
// A lista dos valores lidos sem dúvida: o editor que abre avisa quem está em cima (E: "Confirmar laudo" não liga com
// um número digitado e não guardado), o valor que falhou fica marcado na lista e na página recolhida (F), o campo
// abre sem ponto de milhar (A) e o valor no papel em outra unidade, sem a conta, não tem "Mudar" (C).
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ErroDaApi } from '../../api/erros.ts'
import type { ItemDaConferencia, PaginaDaConferencia } from '../../api/modelos.ts'
import { PaginasRecolhidas, ValoresLidos } from './Valores.tsx'

function item(id: string, nome: string, mais: Partial<ItemDaConferencia> = {}): ItemDaConferencia {
  return {
    id,
    pagina: 1,
    ordem: 1,
    nome,
    nomeReconhecido: true,
    impresso: { exame: nome, valor: '7.200', unidade: '/mm³', referencia: null },
    valorLido: 7200,
    unidadeLida: '/mm³',
    emDuvida: false,
    motivos: [],
    decisoesPossiveis: ['certo', 'corrigido', 'nao_e_exame'],
    decisao: null,
    valorCorrigido: null,
    faltaDecidir: false,
    valorQueEntra: 7200,
    unidadeGuardada: '/mm³',
    unidadeDoCampo: '/mm³',
    fatorDoPapel: null,
    casasDecimais: 0,
    decididaPor: null,
    ...mais,
  }
}

const LEUCOCITOS = item('leu', 'Leucócitos')
// O papel em x10³/µL, Exames em /mm³, e o back não manda a conta: não há "Mudar".
const PLAQUETAS = item('plq', 'Plaquetas', {
  impresso: { exame: 'Plaquetas', valor: '323', unidade: 'x10³/µL', referencia: null },
  valorLido: 323,
  unidadeLida: 'x10³/µL',
  valorQueEntra: 323_000,
})

function pagina(semDuvida: ItemDaConferencia[]): PaginaDaConferencia {
  return { numero: 1, estado: 'pronta', confirmada: false, emDuvida: [], semDuvida, faltamDecidir: 0 }
}

afterEach(() => {
  cleanup()
})

function abrirALista(mais: { falhaDe?: (id: string) => ErroDaApi | null; aoEditar?: (id: string, aberto: boolean) => void } = {}) {
  const aoMudar = vi.fn(() => Promise.resolve(true))
  const aoDesistir = vi.fn()
  const vista = render(
    <ValoresLidos
      pagina={pagina([LEUCOCITOS, PLAQUETAS])}
      variasPaginas={false}
      telefone={false}
      aoFechar={() => undefined}
      aoMudar={aoMudar}
      aoDesistir={aoDesistir}
      aoEditar={mais.aoEditar}
      guardandoId={() => false}
      falhaDe={mais.falhaDe ?? (() => null)}
    />,
  )
  return { vista, aoMudar, aoDesistir }
}

describe('os valores lidos sem dúvida', () => {
  it('o editor aberto avisa quem está em cima, ao abrir, ao cancelar e ao fechar a lista com ele aberto (E)', () => {
    const aoEditar = vi.fn()
    const { vista } = abrirALista({ aoEditar })
    fireEvent.click(screen.getByRole('button', { name: /^Leucócitos/ }))
    expect(aoEditar).toHaveBeenLastCalledWith('leu', true)
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
    expect(aoEditar).toHaveBeenLastCalledWith('leu', false)

    fireEvent.click(screen.getByRole('button', { name: /^Leucócitos/ }))
    expect(aoEditar).toHaveBeenLastCalledWith('leu', true)
    vista.unmount()
    expect(aoEditar).toHaveBeenLastCalledWith('leu', false)
  })

  it('o campo abre com o valor sem ponto de milhar, e Enter guarda o mesmo valor sem pergunta (A)', () => {
    const { aoMudar } = abrirALista()
    fireEvent.click(screen.getByRole('button', { name: /^Leucócitos/ }))
    const campo = screen.getByRole('textbox')
    expect((campo as HTMLInputElement).value).toBe('7200')
    fireEvent.keyDown(campo, { key: 'Enter' })
    expect(aoMudar).toHaveBeenCalledWith(LEUCOCITOS, 7200)
    expect(screen.queryByText('O ponto separa decimais ou milhares?')).toBeNull()
  })

  it('o valor no papel em outra unidade, sem a conta, não tem "Mudar" (C)', () => {
    abrirALista()
    expect(screen.queryByRole('button', { name: /^Plaquetas/ })).toBeNull()
    expect(screen.getByText('Plaquetas')).toBeTruthy()
  })

  it('o valor que falhou fica marcado na lista (F)', () => {
    const falha = new ErroDaApi('rede', 0, null, 'decidir')
    abrirALista({ falhaDe: (id) => (id === 'leu' ? falha : null) })
    expect(screen.getByRole('button', { name: /^Leucócitos, .*, não guardado\. Mudar$/ })).toBeTruthy()
    expect(screen.getByText('não guardado')).toBeTruthy()
  })

  it('e na página recolhida, com a página fechada (F)', () => {
    const falha = new ErroDaApi('rede', 0, null, 'decidir')
    render(
      <PaginasRecolhidas
        paginas={[pagina([LEUCOCITOS, PLAQUETAS])]}
        variasPaginas={false}
        telefone={false}
        aoVer={() => undefined}
        falhaDe={(id) => (id === 'leu' ? falha : null)}
      />,
    )
    expect(screen.getByText('Não foi guardado: Leucócitos.')).toBeTruthy()
  })
})
