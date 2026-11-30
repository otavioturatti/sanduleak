// Quem guardou cada decisão (LACUNA): a médica nível tudo pode mudar um valor do laudo que a família conferiu, e o
// valor mudado fica com o nome dela (decisão do Arthur de 28/11/2026). Dados fictícios.
import { describe, expect, it } from 'vitest'
import type * as e from '../../../contrato/esquemas.ts'
import type { Pessoa } from '../modelos.ts'
import { contextoVazio, type ContextoDoAdaptador } from './comum.ts'
import { adaptarConferencia } from './conferencia.ts'

const FAMILIA = '01926a00-0000-7000-8000-000000000001'
const MEDICA = '01926a00-0000-7000-8000-000000000002'

const PESSOAS: Pessoa[] = [
  { id: FAMILIA, nome: null, grupo: 'familia', papel: 'responsavel', nivel: null, conselho: null, verificado: false, ativo: true, ehVoce: false },
  { id: MEDICA, nome: 'Dra. Iolanda Ferraz Quintal', grupo: 'saude', papel: 'profissional', nivel: null, conselho: 'CRM', verificado: true, ativo: true, ehVoce: true },
]

const MEDICA_OLHA: ContextoDoAdaptador = {
  eu: { id: MEDICA, nome: 'Dra. Iolanda Ferraz Quintal', tipoDeConta: 'profissional', verificado: true },
  perfil: 'profissional_tudo',
  pessoas: PESSOAS,
}
const FAMILIA_OLHA: ContextoDoAdaptador = { eu: { id: FAMILIA, nome: null, tipoDeConta: 'responsavel', verificado: false }, perfil: 'responsavel', pessoas: PESSOAS }

function glicada(decididaPor: string | null | undefined): e.Leitura {
  return {
    readingId: '01926a00-0000-7000-8000-0000000000f1',
    ordem: 2,
    impresso: { exame: 'HEMOGLOBINA GLICADA (HbA1c)', valor: '5,0', unidade: '%', referencia: '4,0 a 5,6 %' },
    exameId: 'hemoglobina_glicada',
    exameNome: 'Hemoglobina glicada (HbA1c)',
    valor: 5,
    unidade: '%',
    valorPadrao: 5,
    unidadePadrao: '%',
    situacao: 'aceitar',
    motivos: [],
    decisao: decididaPor ? 'corrigido' : null,
    valorCorrigido: decididaPor ? 5.2 : null,
    ...(decididaPor === undefined ? {} : { decididaPor }),
  }
}

function item(bruto: e.Leitura, ctx?: ContextoDoAdaptador) {
  const c = adaptarConferencia('01926a00-0000-7000-8000-0000000000d2', {
    nomeConfere: true,
    dataColeta: { valor: '2023-10-17', situacao: 'aceitar', motivos: [] },
    paginas: [{ numero: 1, estado: 'pronta', confirmada: true, itens: [bruto] }],
  }, ctx)
  return c.paginas[0]?.semDuvida[0]
}

describe('quem guardou a decisão', () => {
  it('a médica que mudou vê "você"; a família vê o nome dela', () => {
    expect(item(glicada(MEDICA), MEDICA_OLHA)?.decididaPor).toEqual({ id: MEDICA, ehVoce: true, nome: 'Dra. Iolanda Ferraz Quintal' })
    expect(item(glicada(MEDICA), FAMILIA_OLHA)?.decididaPor).toEqual({ id: MEDICA, ehVoce: false, nome: 'Dra. Iolanda Ferraz Quintal' })
    expect(item(glicada(MEDICA), MEDICA_OLHA)?.valorQueEntra).toBe(5.2)
  })

  it('sem decisão, ou no back de hoje (sem o campo), ninguém', () => {
    expect(item(glicada(null), MEDICA_OLHA)?.decididaPor).toBeNull()
    expect(item(glicada(undefined))?.decididaPor).toBeNull()
    expect(item(glicada(MEDICA), contextoVazio('profissional_tudo'))?.decididaPor).toEqual({ id: MEDICA, ehVoce: false, nome: null })
  })
})
