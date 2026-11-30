// O relógio da espera de um documento em leitura (achado I5 da revisão de 29/11/2026): o tempo com a aba oculta não
// conta como "nada mudou", e a volta da aba recomeça a espera, para a tela consultar antes de concluir.
import { describe, expect, it } from 'vitest'
import { ESPERA, aoMudarAAba, aoVerNovidade, proximoPasso, relogioNovo, situacaoDaEspera } from './acompanhar.ts'

const MINUTO = 60_000

describe('a espera com a aba oculta', () => {
  it('aba oculta vem antes da espera esgotada: com ela oculta, nada se conclui', () => {
    expect(proximoPasso({ status: 'lendo', desdeOEnvioMs: 0, semNovidadeHaMs: ESPERA.semNovidadeMaxima, abaVisivel: false })).toEqual({
      tipo: 'parar',
      motivo: 'aba_oculta',
    })
  })

  it('sete minutos no WhatsApp não são "nada mudou nos últimos 6 minutos"', () => {
    const inicio = 1_000_000
    let relogio = relogioNovo(inicio)
    relogio = aoMudarAAba(relogio, false, inicio + MINUTO)
    expect(situacaoDaEspera('lendo', relogio, inicio + 8 * MINUTO)).toBe('aba_oculta')
    relogio = aoMudarAAba(relogio, true, inicio + 8 * MINUTO)
    expect(relogio.ocultaDesde).toBeNull()
    expect(situacaoDaEspera('lendo', relogio, inicio + 8 * MINUTO)).toBe('consultando')
    // Na volta a espera recomeça: o limite conta só com a aba à vista.
    expect(situacaoDaEspera('lendo', relogio, inicio + 8 * MINUTO + ESPERA.semNovidadeMaxima - 1)).toBe('consultando')
    expect(situacaoDaEspera('lendo', relogio, inicio + 8 * MINUTO + ESPERA.semNovidadeMaxima)).toBe('espera_esgotada')
  })

  it('esconder duas vezes guarda o primeiro instante; mostrar sem ter escondido não muda nada', () => {
    const relogio = aoMudarAAba(relogioNovo(0), false, 10)
    expect(aoMudarAAba(relogio, false, 20)).toEqual(relogio)
    const visivel = relogioNovo(0)
    expect(aoMudarAAba(visivel, true, 50)).toBe(visivel)
  })

  it('com a aba à vista e sem novidade, a espera esgota no limite; novidade recomeça a conta', () => {
    const relogio = relogioNovo(0)
    expect(situacaoDaEspera('lendo', relogio, ESPERA.semNovidadeMaxima)).toBe('espera_esgotada')
    expect(situacaoDaEspera('lendo', aoVerNovidade(relogio, MINUTO), ESPERA.semNovidadeMaxima)).toBe('consultando')
    expect(situacaoDaEspera('aguardando_conferencia', relogio, ESPERA.semNovidadeMaxima)).toBe('terminou')
  })

  it('o relógio que nasce com a aba oculta já conta como oculta', () => {
    expect(situacaoDaEspera('lendo', relogioNovo(0, false), 10 * MINUTO)).toBe('aba_oculta')
  })
})
