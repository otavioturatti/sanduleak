import { describe, expect, it } from 'vitest'
import type { Leitura, Leituras, PaginaDeLeituras } from '../../../contrato/esquemas.ts'
import { isoLocal } from '../formatar.ts'
import {
  decisaoQueVale,
  decisoesPossiveis,
  faltaParaConfirmar,
  hojeEmUtc,
  hojeMaisEstrito,
  precisaInformarDataDaColeta,
  problemaDaDataInformada,
  proximaPaginaAConfirmar,
  proximoSemDecisao,
  resumir,
  unidadeDaCorrecao,
  unidadeImpressaDifere,
  valorQueEntra,
} from './conferencia.ts'

let contador = 0
function item(mudancas: Partial<Leitura> = {}): Leitura {
  contador += 1
  return {
    readingId: `00000000-0000-4000-8000-${String(contador).padStart(12, '0')}`,
    ordem: contador,
    impresso: { exame: 'GLICOSE - SORO', valor: '82', unidade: 'mg/dL', referencia: '70 a 99 mg/dL' },
    exameId: 'glicose',
    exameNome: 'Glicose',
    valor: 82,
    unidade: 'mg/dL',
    valorPadrao: 82,
    unidadePadrao: 'mg/dL',
    situacao: 'aceitar',
    motivos: [],
    decisao: null,
    valorCorrigido: null,
    ...mudancas,
  }
}

function pagina(itens: Leitura[], mudancas: Partial<PaginaDeLeituras> = {}): PaginaDeLeituras {
  return { numero: 1, estado: 'pronta', confirmada: false, itens, ...mudancas }
}

const DATA_ACEITA: Leituras['dataColeta'] = { valor: '2024-03-19', situacao: 'aceitar', motivos: [] }
const HOJE = '2026-11-26'

describe('decisoesPossiveis', () => {
  it('oferece as três quando há exame e valor convertido', () => {
    expect(decisoesPossiveis(item())).toEqual(['certo', 'corrigido', 'nao_e_exame'])
  })

  it('tira "certo" quando não há valor convertido', () => {
    expect(decisoesPossiveis(item({ valorPadrao: null }))).toEqual(['corrigido', 'nao_e_exame'])
  })

  it('só deixa "não é exame" quando o exame não foi reconhecido', () => {
    expect(decisoesPossiveis(item({ exameId: null, valorPadrao: null }))).toEqual(['nao_e_exame'])
  })
})

describe('o que entra na curva', () => {
  it('item aceito e sem decisão conta como certo', () => {
    expect(decisaoQueVale(item())).toBe('certo')
    expect(valorQueEntra(item())).toBe(82)
  })

  it('item em dúvida sem decisão não entra', () => {
    const emDuvida = item({ situacao: 'confirmar', motivos: ['fora_da_faixa_plausivel'], valorPadrao: 51 })
    expect(decisaoQueVale(emDuvida)).toBeNull()
    expect(valorQueEntra(emDuvida)).toBeNull()
  })

  it('corrigido entra com o valor corrigido, não com o lido', () => {
    const corrigido = item({ situacao: 'confirmar', valorPadrao: 51, decisao: 'corrigido', valorCorrigido: 5.1 })
    expect(valorQueEntra(corrigido)).toBe(5.1)
  })

  it('"não é exame" e item sem exame reconhecido ficam de fora', () => {
    expect(valorQueEntra(item({ decisao: 'nao_e_exame' }))).toBeNull()
    expect(valorQueEntra(item({ exameId: null, decisao: 'certo' }))).toBeNull()
  })

  it('item aceito sem valor convertido fica de fora, como o back faz', () => {
    expect(valorQueEntra(item({ valorPadrao: null }))).toBeNull()
  })
})

describe('unidade da correção', () => {
  it('usa a unidade padrão do item quando ela veio', () => {
    expect(unidadeDaCorrecao(item())).toEqual({ unidade: 'mg/dL', conhecida: true })
  })

  it('cai na unidade do catálogo quando o item não trouxe', () => {
    expect(unidadeDaCorrecao(item({ unidadePadrao: null }), 'mg/dL')).toEqual({ unidade: 'mg/dL', conhecida: true })
  })

  it('diz que não conhece quando não há de onde tirar', () => {
    expect(unidadeDaCorrecao(item({ unidadePadrao: null }))).toEqual({ unidade: null, conhecida: false })
  })

  it('nota unidade impressa diferente da de gravação, sem ligar para espaço e caixa', () => {
    const emMmol = item({ impresso: { exame: 'Glicose', valor: '5,2', unidade: 'mmol/L', referencia: null } })
    expect(unidadeImpressaDifere(emMmol, 'mg/dL')).toBe(true)
    expect(unidadeImpressaDifere(item({ impresso: { exame: 'x', valor: '1', unidade: 'MG / DL', referencia: null } }), 'mg/dL')).toBe(false)
    expect(unidadeImpressaDifere(item({ impresso: { exame: 'x', valor: '1', unidade: null, referencia: null } }), 'mg/dL')).toBe(false)
  })
})

describe('data da coleta', () => {
  it('só dispensa a data informada quando a lida veio aceita', () => {
    expect(precisaInformarDataDaColeta({ dataColeta: DATA_ACEITA })).toBe(false)
    expect(precisaInformarDataDaColeta({ dataColeta: null })).toBe(true)
    expect(precisaInformarDataDaColeta({ dataColeta: { valor: null, situacao: 'confirmar', motivos: ['sem_data_de_coleta'] } })).toBe(true)
    expect(
      precisaInformarDataDaColeta({ dataColeta: { valor: '2024-03-19', situacao: 'confirmar', motivos: ['coleta_longe_da_liberacao'] } }),
    ).toBe(true)
  })

  it('confere formato, dia que existe e data futura', () => {
    expect(problemaDaDataInformada(null, HOJE)).toBe('vazia')
    expect(problemaDaDataInformada('  ', HOJE)).toBe('vazia')
    expect(problemaDaDataInformada('19/03/2024', HOJE)).toBe('formato')
    expect(problemaDaDataInformada('2024-02-30', HOJE)).toBe('formato')
    expect(problemaDaDataInformada('2026-11-27', HOJE)).toBe('futura')
    expect(problemaDaDataInformada('2026-11-26', HOJE)).toBeNull()
    expect(problemaDaDataInformada('2024-03-19', HOJE)).toBeNull()
  })

  it('usa o dia em UTC, como o back', () => {
    expect(hojeEmUtc(new Date('2026-11-26T23:30:00-03:00'))).toBe('2026-11-27')
  })

  it('o hoje mais estrito é o menor entre o dia local e o dia em UTC, em qualquer fuso', () => {
    for (const instante of ['2026-11-26T23:30:00-03:00', '2026-11-27T01:30:00+09:00', '2026-11-27T12:00:00Z']) {
      const agora = new Date(instante)
      const estrito = hojeMaisEstrito(agora)
      expect([hojeEmUtc(agora), isoLocal(agora)]).toContain(estrito)
      expect(estrito <= hojeEmUtc(agora)).toBe(true)
      expect(estrito <= isoLocal(agora)).toBe(true)
    }
  })
})

describe('faltaParaConfirmar', () => {
  it('nada falta numa página lida, sem dúvida e com data aceita', () => {
    expect(faltaParaConfirmar(pagina([item(), item()]), { dataColeta: DATA_ACEITA }, null, HOJE)).toEqual([])
  })

  it('lista os itens em dúvida sem decisão, na ordem', () => {
    const a = item({ situacao: 'confirmar' })
    const b = item({ situacao: 'confirmar', decisao: 'certo' })
    const c = item({ situacao: 'confirmar' })
    expect(faltaParaConfirmar(pagina([a, b, c]), { dataColeta: DATA_ACEITA }, null, HOJE)).toEqual([
      { tipo: 'decisoes', itens: [a.readingId, c.readingId] },
    ])
  })

  it('pede a data quando a lida não foi aceita, e aceita a informada', () => {
    const semData: Leituras['dataColeta'] = { valor: null, situacao: 'confirmar', motivos: ['sem_data_de_coleta'] }
    expect(faltaParaConfirmar(pagina([item()]), { dataColeta: semData }, null, HOJE)).toEqual([
      { tipo: 'data_da_coleta', problema: 'vazia' },
    ])
    expect(faltaParaConfirmar(pagina([item()]), { dataColeta: semData }, '2024-03-19', HOJE)).toEqual([])
  })

  it('junta decisões e data, decisões primeiro', () => {
    const falta = faltaParaConfirmar(pagina([item({ situacao: 'confirmar' })]), { dataColeta: null }, '2030-01-01', HOJE)
    expect(falta.map((f) => f.tipo)).toEqual(['decisoes', 'data_da_coleta'])
  })

  it('não deixa confirmar página que não está pronta ou já foi confirmada', () => {
    expect(faltaParaConfirmar(pagina([], { estado: 'lendo' }), { dataColeta: DATA_ACEITA }, null, HOJE)).toEqual([{ tipo: 'pagina_nao_pronta' }])
    expect(faltaParaConfirmar(pagina([], { estado: 'falhou' }), { dataColeta: DATA_ACEITA }, null, HOJE)).toEqual([{ tipo: 'pagina_nao_pronta' }])
    expect(faltaParaConfirmar(pagina([item()], { confirmada: true }), { dataColeta: DATA_ACEITA }, null, HOJE)).toEqual([
      { tipo: 'pagina_ja_confirmada' },
    ])
  })
})

describe('resumo e próximos passos', () => {
  const duvida1 = item({ situacao: 'confirmar' })
  const duvida2 = item({ situacao: 'confirmar', decisao: 'nao_e_exame' })
  const leituras: Pick<Leituras, 'paginas'> = {
    paginas: [
      pagina([item({ situacao: 'confirmar', decisao: 'certo' })], { numero: 1, confirmada: true }),
      pagina([item(), duvida2, duvida1], { numero: 2 }),
      pagina([], { numero: 3, estado: 'lendo' }),
      pagina([], { numero: 4, estado: 'falhou' }),
    ],
  }

  it('conta páginas e itens sem somar o que já foi confirmado', () => {
    expect(resumir(leituras)).toEqual({
      paginas: 4,
      paginasAConfirmar: 1,
      paginasConfirmadas: 1,
      paginasEmLeitura: 1,
      paginasQueFalharam: 1,
      itens: 4,
      itensEmDuvida: 2,
      itensSemDecisao: 1,
    })
  })

  it('aponta o próximo item sem decisão e a próxima página a confirmar', () => {
    expect(proximoSemDecisao(leituras)).toEqual({ pagina: 2, readingId: duvida1.readingId })
    expect(proximaPaginaAConfirmar(leituras)).toBe(2)
  })

  it('devolve nulo quando não há mais nada', () => {
    const tudoFeito = { paginas: [pagina([item()], { confirmada: true })] }
    expect(proximoSemDecisao(tudoFeito)).toBeNull()
    expect(proximaPaginaAConfirmar(tudoFeito)).toBeNull()
  })
})
