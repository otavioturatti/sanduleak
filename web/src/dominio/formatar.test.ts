import { describe, expect, it } from 'vitest'
import {
  comMaiuscula,
  dataCurta,
  idade,
  iniciais,
  laboratorioCurto,
  laboratorioNoTitulo,
  lerNumero,
  lerNumeroDigitado,
  numero,
  numeroSemMilhar,
  plural,
  primeiroNomeDe,
  tituloDoLaudo,
} from './formatar'

describe('lerNumeroDigitado: a tabela inteira', () => {
  const numero = (valor: number) => ({ tipo: 'numero', valor })
  const ambiguo = (decimal: number, milhar: number) => ({ tipo: 'ambiguo', decimal, milhar })

  it.each([
    // vírgula é sempre o decimal
    ['14,5', numero(14.5)],
    [' 0,52 ', numero(0.52)],
    [',5', numero(0.5)],
    ['5,', numero(5)],
    ['0,125', numero(0.125)],
    ['1,025', numero(1.025)],
    // com vírgula, o ponto só vale como milhar bem formado
    ['7.200,5', numero(7200.5)],
    ['1.000,00', numero(1000)],
    ['1.250.000,75', numero(1250000.75)],
    // inteiros (o zero à esquerda some; espaço entre os milhares também)
    ['265', numero(265)],
    ['042', numero(42)],
    ['1 250', numero(1250)],
    // zero à esquerda nunca abre milhar
    ['0.125', numero(0.125)],
    ['0.005', numero(0.005)],
    ['00.125', numero(0.125)],
    // um ponto com uma, duas, quatro ou mais casas: decimal
    ['5.1', numero(5.1)],
    ['2.4', numero(2.4)],
    ['12.50', numero(12.5)],
    ['1.0250', numero(1.025)],
    ['.5', numero(0.5)],
    ['5.', numero(5)],
    // quatro ou mais dígitos antes do ponto: não é milhar bem formado, é decimal
    ['1234.567', numero(1234.567)],
    // dois ou mais grupos de três: milhar
    ['1.250.000', numero(1250000)],
    ['323.000.000', numero(323000000)],
    // um ponto e exatamente três casas, sem vírgula: ambíguo
    ['1.025', ambiguo(1.025, 1025)],
    ['7.200', ambiguo(7.2, 7200)],
    ['12.500', ambiguo(12.5, 12500)],
    ['250.000', ambiguo(250, 250000)],
    ['323.000', ambiguo(323, 323000)],
    // sinal de menos (excesso de base), também o sinal tipográfico
    ['-3', numero(-3)],
    ['-2,1', numero(-2.1)],
    ['−2,1', numero(-2.1)],
    ['-0', numero(0)],
    ['-1.025', ambiguo(-1.025, -1025)],
  ])('"%s"', (texto, esperado) => {
    expect(lerNumeroDigitado(texto)).toEqual(esperado)
  })

  it.each(['', '   ', ',', '.', '-', '--3', '+3', 'abc', 'cinco', '12 mg', '1e5', '1.2.3', '1..2', '7.20,5', '7,200,5', '1,000.5', '5,1.2', '0.125.000'])(
    'recusa "%s"',
    (texto) => {
      expect(lerNumeroDigitado(texto)).toBeNull()
    },
  )

  it('número grande demais para a conta vira nada, não infinito', () => {
    expect(lerNumeroDigitado('9'.repeat(400))).toBeNull()
  })
})

describe('lerNumero', () => {
  it('devolve o número quando não há dúvida', () => {
    expect(lerNumero('14,5')).toBe(14.5)
    expect(lerNumero('0.125')).toBe(0.125)
    expect(lerNumero('7.200,5')).toBe(7200.5)
    expect(lerNumero('1.250.000')).toBe(1250000)
  })
  it('não escolhe calado quando o ponto deixa dúvida', () => {
    expect(lerNumero('1.025')).toBeNull()
    expect(lerNumero('7.200')).toBeNull()
  })
  it('recusa o que não é número', () => {
    expect(lerNumero('')).toBeNull()
    expect(lerNumero('12 mg')).toBeNull()
  })
})

describe('numeroSemMilhar', () => {
  it('escreve cada leitura sem o ponto que deixaria dúvida', () => {
    expect(numeroSemMilhar(1025)).toBe('1025')
    expect(numeroSemMilhar(1.025)).toBe('1,025')
    expect(numeroSemMilhar(323000)).toBe('323000')
    expect(numeroSemMilhar(7.2)).toBe('7,2')
  })
})

describe('formatos', () => {
  it('escreve número em português', () => {
    expect(numero(12.4, 1)).toBe('12,4')
    expect(numero(7200, 0)).toBe('7.200')
  })
  it('escreve data sem trocar de dia', () => {
    expect(dataCurta('2026-11-16')).toBe('16/11/2026')
  })
  it('calcula idade', () => {
    expect(idade('2019-08-20', new Date(2026, 10, 21))).toBe('7 anos')
    expect(idade('2019-12-20', new Date(2026, 10, 21))).toBe('6 anos')
  })
  it('faz plural e iniciais', () => {
    expect(plural(1, 'valor', 'valores')).toBe('1 valor')
    expect(plural(3, 'valor', 'valores')).toBe('3 valores')
    expect(iniciais('Dra. Marina Costa')).toBe('MC')
    expect(iniciais('Theo Almeida')).toBe('TA')
  })
})

describe('nomes e títulos', () => {
  it('o primeiro nome, sem artigo', () => {
    expect(primeiroNomeDe('  Benício Pedrassi Ervedal ')).toBe('Benício')
  })
  it('só a primeira letra sobe; o resto do texto é o de quem escreveu', () => {
    expect(comMaiuscula('frases curtas, com apoio visual.')).toBe('Frases curtas, com apoio visual.')
    expect(comMaiuscula('é bom avisar antes.')).toBe('É bom avisar antes.')
    expect(comMaiuscula('3 pausas por manhã')).toBe('3 pausas por manhã')
    expect(comMaiuscula('')).toBe('')
  })
  it('o laboratório no título do laudo', () => {
    expect(tituloDoLaudo('Laboratório Quelvara de Análises Clínicas')).toBe('Laudo de exames, Laboratório Quelvara')
    expect(tituloDoLaudo(null)).toBe('Laudo de exames')
    expect(laboratorioNoTitulo('Lumeral Medicina Diagnóstica')).toBe('Lumeral Medicina Diagnóstica')
    expect(laboratorioCurto('Laboratório Quelvara de Análises Clínicas')).toBe('Quelvara')
  })
})
