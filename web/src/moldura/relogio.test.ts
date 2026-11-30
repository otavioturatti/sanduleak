// @vitest-environment jsdom
// O relógio de falta de uso da conta de escola, contado entre as abas do mesmo navegador (I6 da revisão de 29/11):
// uma aba parada não derruba a aba em uso, o "Continuar aqui" de uma vale para todas, e no navegador só fica o
// instante do último uso. Só dado fictício.
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  CHAVE_DO_ULTIMO_USO,
  esquecerUltimoUso,
  INTERVALO_ENTRE_ESCRITAS_MS,
  lerUltimoUso,
  UsoEntreAbas,
  type ArmazenamentoDoUso,
} from '../sessao/entreAbas.ts'
import {
  AVISO_ANTES_DE_FECHAR_MS,
  faseDoUso,
  msAteAProximaFase,
  proximaFase,
  TEMPO_SEM_USO_ATE_FECHAR_MS,
  useRelogioDeUso,
} from './relogioDeUso.ts'

const MINUTO = 60_000
const INICIO = Date.parse('2026-11-29T10:00:00.000Z')

/** O armazenamento do navegador, dividido pelas abas; avisa as abas quando alguém grava (o evento `storage`). */
function armazenamentoDividido() {
  const valores = new Map<string, string>()
  const ouvintes = new Set<() => void>()
  const armazenamento: ArmazenamentoDoUso = {
    getItem: (chave) => valores.get(chave) ?? null,
    setItem: (chave, valor) => {
      valores.set(chave, valor)
      for (const ouvinte of ouvintes) ouvinte()
    },
    removeItem: (chave) => {
      valores.delete(chave)
    },
  }
  const ouvirOutras = (aoMudar: () => void) => {
    ouvintes.add(aoMudar)
    return () => {
      ouvintes.delete(aoMudar)
    }
  }
  return { valores, armazenamento, ouvirOutras }
}

describe('as fases do relógio', () => {
  const avisar = TEMPO_SEM_USO_ATE_FECHAR_MS - AVISO_ANTES_DE_FECHAR_MS

  it('fecha depois de 10 minutos sem toque nem tecla, com 1 minuto de aviso antes', () => {
    expect(TEMPO_SEM_USO_ATE_FECHAR_MS).toBe(10 * MINUTO)
    expect(AVISO_ANTES_DE_FECHAR_MS).toBe(MINUTO)
    expect(faseDoUso(0)).toBe('em_uso')
    expect(faseDoUso(avisar - 1)).toBe('em_uso')
    expect(faseDoUso(avisar)).toBe('avisando')
    expect(faseDoUso(TEMPO_SEM_USO_ATE_FECHAR_MS - 1)).toBe('avisando')
    expect(faseDoUso(TEMPO_SEM_USO_ATE_FECHAR_MS)).toBe('fechar')
    expect(faseDoUso(TEMPO_SEM_USO_ATE_FECHAR_MS * 6)).toBe('fechar')
  })

  it('sabe quanto falta para a próxima fase, também depois de a aba voltar do segundo plano', () => {
    expect(msAteAProximaFase(0)).toBe(avisar)
    expect(msAteAProximaFase(avisar - 1000)).toBe(1000)
    expect(msAteAProximaFase(avisar)).toBe(AVISO_ANTES_DE_FECHAR_MS)
    expect(msAteAProximaFase(TEMPO_SEM_USO_ATE_FECHAR_MS - 1)).toBe(1)
    expect(msAteAProximaFase(TEMPO_SEM_USO_ATE_FECHAR_MS)).toBeNull()
  })

  it('fechar não volta atrás, nem com um uso que chegue depois', () => {
    expect(proximaFase('fechar', 0)).toBe('fechar')
    expect(proximaFase('avisando', 0)).toBe('em_uso')
    expect(proximaFase('em_uso', avisar)).toBe('avisando')
  })
})

describe('o uso dividido entre as abas', () => {
  it('a aba parada conta o uso da outra: o último uso é o mais recente das duas', () => {
    let agora = INICIO
    const { armazenamento } = armazenamentoDividido()
    const parada = new UsoEntreAbas({ armazenamento, agora: () => agora })
    const emUso = new UsoEntreAbas({ armazenamento, agora: () => agora })
    agora += 6 * MINUTO
    emUso.usar()
    agora += 5 * MINUTO
    // A parada está há 11 minutos sem uso dela, mas a outra foi usada há 5.
    expect(parada.semUsoHaMs()).toBe(5 * MINUTO)
    expect(faseDoUso(parada.semUsoHaMs())).toBe('em_uso')
  })

  it('cada tecla não vai ao disco: no máximo uma escrita por segundo, e "Continuar aqui" grava na hora', () => {
    let agora = INICIO
    const { armazenamento } = armazenamentoDividido()
    const escritas = vi.spyOn(armazenamento, 'setItem')
    const aba = new UsoEntreAbas({ armazenamento, agora: () => agora })
    expect(escritas).toHaveBeenCalledTimes(1)
    agora += INTERVALO_ENTRE_ESCRITAS_MS / 2
    aba.usar()
    expect(escritas).toHaveBeenCalledTimes(1)
    agora += INTERVALO_ENTRE_ESCRITAS_MS
    aba.usar()
    expect(escritas).toHaveBeenCalledTimes(2)
    agora += 10
    aba.continuar()
    expect(escritas).toHaveBeenCalledTimes(3)
    expect(lerUltimoUso(armazenamento)).toBe(agora)
  })

  it('no navegador fica só um instante, com o nome combinado, e ele some ao sair', () => {
    const { armazenamento, valores } = armazenamentoDividido()
    new UsoEntreAbas({ armazenamento, agora: () => INICIO })
    expect([...valores.entries()]).toEqual([[CHAVE_DO_ULTIMO_USO, String(INICIO)]])
    esquecerUltimoUso(armazenamento)
    expect(valores.size).toBe(0)
    expect(lerUltimoUso(armazenamento)).toBe(0)
  })

  it('um instante no futuro vale como agora e é regravado: a entrada volta a poder fechar', () => {
    let agora = INICIO
    const { armazenamento } = armazenamentoDividido()
    const aba = new UsoEntreAbas({ armazenamento, agora: () => agora })
    // Alguém gravou um instante uma hora à frente (ou o relógio da máquina voltou uma hora).
    armazenamento.setItem(CHAVE_DO_ULTIMO_USO, String(INICIO + 60 * MINUTO))
    expect(aba.ultimoUso()).toBe(INICIO)
    expect(lerUltimoUso(armazenamento)).toBe(INICIO)
    agora += 10 * MINUTO
    expect(aba.semUsoHaMs()).toBe(10 * MINUTO)
    expect(faseDoUso(aba.semUsoHaMs())).toBe('fechar')
  })

  it('valor estranho no armazenamento não vale como uso, e sem armazenamento cada aba conta o dela', () => {
    const { armazenamento } = armazenamentoDividido()
    armazenamento.setItem(CHAVE_DO_ULTIMO_USO, 'Benício')
    expect(lerUltimoUso(armazenamento)).toBe(0)
    let agora = INICIO
    const sozinha = new UsoEntreAbas({ armazenamento: undefined, agora: () => agora })
    agora += 3 * MINUTO
    expect(sozinha.semUsoHaMs()).toBe(3 * MINUTO)
  })
})

describe('o relógio em duas abas', () => {
  let agora = INICIO

  beforeEach(() => {
    vi.useFakeTimers()
    agora = INICIO
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  /** Anda o relógio da máquina e os temporizadores juntos, de 10 em 10 segundos. */
  function andar(ms: number): void {
    for (let passo = 0; passo < ms; passo += 10_000) {
      const agoraMesmo = Math.min(10_000, ms - passo)
      agora += agoraMesmo
      act(() => {
        vi.advanceTimersByTime(agoraMesmo)
      })
    }
  }

  function duasAbas() {
    const { armazenamento, ouvirOutras } = armazenamentoDividido()
    const alvo1 = new EventTarget()
    const alvo2 = new EventTarget()
    const relogio = () => agora
    const aba1 = renderHook(() => useRelogioDeUso(true, { alvo: alvo1, armazenamento, ouvirOutras, agora: relogio }))
    const aba2 = renderHook(() => useRelogioDeUso(true, { alvo: alvo2, armazenamento, ouvirOutras, agora: relogio }))
    const tecla = (alvo: EventTarget) =>
      act(() => {
        alvo.dispatchEvent(new Event('keydown'))
      })
    return { aba1, aba2, alvo1, alvo2, tecla }
  }

  it('a aba parada não avisa nem fecha enquanto a outra está em uso', () => {
    const { aba1, aba2, alvo2, tecla } = duasAbas()
    andar(6 * MINUTO)
    tecla(alvo2)
    andar(4 * MINUTO)
    // 10 minutos sem uso na aba 1, mas a aba 2 foi usada há 4.
    expect(aba1.result.current.fase).toBe('em_uso')
    expect(aba2.result.current.fase).toBe('em_uso')
    andar(MINUTO)
    expect(aba1.result.current.fase).toBe('em_uso')
  })

  it('sem uso em nenhuma, as duas avisam juntas; "Continuar aqui" numa vale para as duas', () => {
    const { aba1, aba2 } = duasAbas()
    andar(9 * MINUTO + 20_000)
    expect(aba1.result.current.fase).toBe('avisando')
    expect(aba2.result.current.fase).toBe('avisando')
    act(() => {
      aba2.result.current.continuar()
    })
    expect(aba2.result.current.fase).toBe('em_uso')
    expect(aba1.result.current.fase).toBe('em_uso')
  })

  it('enquanto avisa, uma tecla qualquer não volta o relógio', () => {
    const { aba1, alvo1, tecla } = duasAbas()
    andar(9 * MINUTO + 20_000)
    expect(aba1.result.current.fase).toBe('avisando')
    tecla(alvo1)
    andar(20_000)
    expect(aba1.result.current.fase).toBe('avisando')
  })

  it('sem ninguém, as duas fecham', () => {
    const { aba1, aba2 } = duasAbas()
    andar(10 * MINUTO + 20_000)
    expect(aba1.result.current.fase).toBe('fechar')
    expect(aba2.result.current.fase).toBe('fechar')
  })
})
