import { describe, expect, it } from 'vitest'
import type { Conferencia, ItemDaConferencia } from '../../api/modelos.ts'
import { laboratorioCurto, laboratorioNoTitulo } from '../../dominio/formatar.ts'
import { diaDaConferencia, quando, tamanhoDoArquivo } from './formato.ts'
import {
  anuncioDaDecisao,
  avaliarDigitado,
  ehDaCrianca,
  ehEnterRepetido,
  estadoDoConfirmar,
  formaDaDecisao,
  lidoNaTela,
  nomeCurto,
  notaDoDigitado,
  oQueEntrou,
  oQueFalta,
  oQueOConfirmarFecha,
  paginaInteiraEmDuvida,
  podeCorrigir,
  podeDigitar,
  podeMudarDepoisDaFamilia,
  referenciaNaTela,
  resumoDaDecisao,
  resumoDosDecididos,
  semRotaDeDescartar,
  soSemGrafico,
  valorConvertidoDe,
  valorNoPapel,
  valorParaOCampo,
} from './regra.ts'

/** A hemoglobina glicada da cena: impressa 5,1 %, lida 51 %, em dúvida por fora do plausível. */
function glicada(mais: Partial<ItemDaConferencia> = {}): ItemDaConferencia {
  return {
    id: 'hb',
    pagina: 1,
    ordem: 2,
    nome: 'Hemoglobina glicada (HbA1c)',
    nomeReconhecido: true,
    impresso: { exame: 'HEMOGLOBINA GLICADA (HbA1c)', valor: '51', unidade: '%', referencia: '4,0 a 5,6 %' },
    valorLido: 51,
    unidadeLida: '%',
    emDuvida: true,
    motivos: ['fora_da_faixa_plausivel'],
    decisoesPossiveis: ['corrigido', 'nao_e_exame'],
    decisao: null,
    valorCorrigido: null,
    faltaDecidir: true,
    valorQueEntra: null,
    unidadeGuardada: '%',
    unidadeDoCampo: '%',
    fatorDoPapel: 1,
    casasDecimais: 1,
    decididaPor: null,
    ...mais,
  }
}

/** As plaquetas do cenário de unidade: impressas 323 x10³/µL, lidas 353, guardadas em /mm³. */
function plaquetas(mais: Partial<ItemDaConferencia> = {}): ItemDaConferencia {
  return glicada({
    id: 'plq',
    nome: 'Plaquetas',
    impresso: { exame: 'Contagem de plaquetas', valor: '353', unidade: 'x10³/µL', referencia: '150 - 450' },
    valorLido: 353,
    unidadeLida: 'x10³/µL',
    unidadeGuardada: '/mm³',
    unidadeDoCampo: 'x10³/µL',
    fatorDoPapel: 1000,
    casasDecimais: 0,
    ...mais,
  })
}

const gama = glicada({
  id: 'gama',
  nome: 'GAMA GT',
  nomeReconhecido: false,
  impresso: { exame: 'GAMA GT', valor: '12', unidade: 'UI/L', referencia: '5 a 25 UI/L' },
  valorLido: 12,
  unidadeLida: 'UI/L',
  motivos: ['nome_nao_reconhecido'],
  decisoesPossiveis: ['nao_e_exame'],
  unidadeGuardada: null,
  unidadeDoCampo: null,
  fatorDoPapel: null,
})

/** Um valor pequeno de três casas (densidade urinária): impresso 1,025, lido 1,025, em dúvida pela página. */
function densidade(mais: Partial<ItemDaConferencia> = {}): ItemDaConferencia {
  return glicada({
    id: 'dens',
    nome: 'Densidade urinária',
    impresso: { exame: 'Densidade', valor: '1,025', unidade: null, referencia: '1,005 a 1,030' },
    valorLido: 1.025,
    unidadeLida: null,
    motivos: ['pagina_suspeita'],
    unidadeGuardada: '',
    unidadeDoCampo: null,
    fatorDoPapel: 1,
    casasDecimais: 3,
    ...mais,
  })
}

const guardar = (digitado: number, valorCorrigido = digitado, igualAoLido = false) => ({ tipo: 'guardar', digitado, valorCorrigido, igualAoLido })

/** As plaquetas como chegam nos dois backs de hoje: papel em x10³/µL, Exames em /mm³, sem a conta da unidade. */
function plaquetasSemConta(mais: Partial<ItemDaConferencia> = {}): ItemDaConferencia {
  return plaquetas({ fatorDoPapel: null, unidadeDoCampo: '/mm³', ...mais })
}

/** Leucócitos lidos sem dúvida no papel em /mm³, como Exames guarda: o campo e o papel na mesma unidade. */
function leucocitosEmMm3(mais: Partial<ItemDaConferencia> = {}): ItemDaConferencia {
  return glicada({
    id: 'leu',
    nome: 'Leucócitos',
    impresso: { exame: 'Leucócitos totais', valor: '7.200', unidade: '/mm³', referencia: null },
    valorLido: 7200,
    unidadeLida: '/mm³',
    emDuvida: false,
    motivos: [],
    decisoesPossiveis: ['certo', 'corrigido', 'nao_e_exame'],
    faltaDecidir: false,
    valorQueEntra: 7200,
    unidadeGuardada: '/mm³',
    unidadeDoCampo: '/mm³',
    fatorDoPapel: null,
    casasDecimais: 0,
    ...mais,
  })
}

describe('o campo do valor em dúvida', () => {
  it('vírgula e ponto valem como decimal', () => {
    expect(avaliarDigitado(glicada(), '5,1')).toEqual(guardar(5.1))
    expect(avaliarDigitado(glicada(), '5.1')).toEqual(guardar(5.1))
  })

  it('campo vazio não guarda, e texto que não é número também não', () => {
    expect(avaliarDigitado(glicada(), '  ')).toEqual({ tipo: 'vazio' })
    expect(avaliarDigitado(glicada(), 'cinco')).toEqual({ tipo: 'invalido' })
  })

  it('o mesmo número que o leitor achou fora do plausível pergunta antes ("É 51 mesmo?"); o "Sim" guarda', () => {
    expect(avaliarDigitado(glicada(), '51')).toEqual({ tipo: 'perguntar', motivo: 'igual_ao_lido', leitura: { digitado: 51, valorCorrigido: 51 } })
    expect(avaliarDigitado(glicada(), '51', { confirmado: 51 })).toEqual(guardar(51, 51, true))
    // Confirmar outro número não vale como resposta da pergunta.
    expect(avaliarDigitado(glicada(), '51', { confirmado: 5.1 }).tipo).toBe('perguntar')
    // O editor dos valores lidos sem dúvida não faz essa pergunta.
    expect(avaliarDigitado(glicada(), '51', { perguntarSeIgualAoLido: false })).toEqual(guardar(51, 51, true))
    // Quem já respondeu "Sim" e volta a "Mudar" não ouve a pergunta de novo.
    expect(avaliarDigitado(glicada({ decisao: 'corrigido', valorCorrigido: 51, faltaDecidir: false }), '51')).toEqual(guardar(51, 51, true))
  })

  it('por outro motivo, o mesmo número é guardado direto', () => {
    const suspeita = glicada({ motivos: ['pagina_suspeita'], valorLido: 82 })
    expect(avaliarDigitado(suspeita, '82')).toEqual(guardar(82, 82, true))
  })

  it('na unidade do papel, com a conta conhecida, guarda já convertido para a de Exames', () => {
    expect(avaliarDigitado(plaquetas(), '323')).toEqual(guardar(323, 323_000))
    expect(notaDoDigitado(plaquetas(), '323')).toEqual({ tipo: 'conversao', guardado: '323.000 /mm³' })
    expect(notaDoDigitado(glicada(), '5,1')).toBeNull()
    expect(notaDoDigitado(plaquetas(), '')).toBeNull()
  })

  it('sem unidade conhecida não há campo', () => {
    const semUnidade = glicada({ fatorDoPapel: null, unidadeGuardada: null, unidadeDoCampo: null })
    expect(podeCorrigir(semUnidade)).toBe(false)
    expect(formaDaDecisao(semUnidade)).toEqual({ tipo: 'sem_grafico' })
    expect(avaliarDigitado(semUnidade, '5,1')).toEqual({ tipo: 'sem_campo' })
    expect(notaDoDigitado(semUnidade, '5,1')).toBeNull()
  })

  it('ao mudar, o campo volta com o valor guardado na unidade do papel, sem ponto de milhar', () => {
    expect(valorParaOCampo(plaquetas({ decisao: 'corrigido', valorCorrigido: 323_000 }))).toBe('323')
    expect(valorParaOCampo(glicada({ decisao: 'corrigido', valorCorrigido: 5.1 }))).toBe('5,1')
    expect(valorParaOCampo(leucocitosEmMm3())).toBe('7200')
    expect(valorParaOCampo(glicada())).toBe('')
  })

  it('a conta de volta para o papel nunca divide por zero nem por fator desconhecido', () => {
    expect(valorNoPapel({ fatorDoPapel: 1000 }, 323_000)).toBe(323)
    expect(valorNoPapel({ fatorDoPapel: 0 }, 12)).toBe(12)
    expect(valorNoPapel({ fatorDoPapel: null }, 12)).toBe(12)
  })
})

describe('o que a tela escreve no campo nunca cai em dúvida (A)', () => {
  // Todo tipo de item com campo, com uma decisão guardada: "Mudar" e Enter guardam o mesmo valor, sem pergunta.
  const itens: [string, ItemDaConferencia][] = [
    ['corrigido, igual ao lido fora do plausível', glicada({ decisao: 'corrigido', valorCorrigido: 51, faltaDecidir: false })],
    ['corrigido com decimal', glicada({ decisao: 'corrigido', valorCorrigido: 5.1, faltaDecidir: false })],
    ['com a conta da unidade (323 x10³/µL vira 323.000 /mm³)', plaquetas({ decisao: 'corrigido', valorCorrigido: 323_000, faltaDecidir: false })],
    ['milhar na mesma unidade do papel (7.200 /mm³)', leucocitosEmMm3()],
    ['milhar corrigido na mesma unidade (250.000 /mm³)', leucocitosEmMm3({ decisao: 'corrigido', valorCorrigido: 250_000 })],
    ['três casas decimais (densidade 1,025)', densidade({ decisao: 'corrigido', valorCorrigido: 1.025, faltaDecidir: false })],
    ['milhão (1.250.000 /mm³)', leucocitosEmMm3({ decisao: 'corrigido', valorCorrigido: 1_250_000 })],
    ['negativo (-2,1)', glicada({ motivos: [], decisao: 'corrigido', valorCorrigido: -2.1, faltaDecidir: false })],
    ['zero vírgula (0,125)', glicada({ motivos: [], decisao: 'corrigido', valorCorrigido: 0.125, faltaDecidir: false })],
  ]
  it.each(itens)('%s', (_, item) => {
    const texto = valorParaOCampo(item)
    const guardado = item.decisao === 'corrigido' ? item.valorCorrigido : item.valorQueEntra
    const avaliacao = avaliarDigitado(item, texto)
    expect(avaliacao.tipo).toBe('guardar')
    expect(avaliacao).toMatchObject({ valorCorrigido: guardado })
    expect(notaDoDigitado(item, texto)?.tipo ?? null).not.toBe('ponto')
  })
})

describe('o ponto com três casas (B): a tela não escolhe', () => {
  it('zero à esquerda é decimal, sem pergunta: "0.125" guarda 0,125', () => {
    expect(avaliarDigitado(glicada({ motivos: ['pagina_suspeita'] }), '0.125')).toEqual(guardar(0.125))
    expect(avaliarDigitado(glicada({ motivos: ['pagina_suspeita'] }), '0.005')).toEqual(guardar(0.005))
  })

  it('"1.025" pergunta com as duas leituras; a nota diz as duas, sem "Será guardado como"', () => {
    expect(avaliarDigitado(densidade(), '1.025')).toEqual({
      tipo: 'perguntar',
      motivo: 'ponto',
      decimal: { digitado: 1.025, valorCorrigido: 1.025 },
      milhar: { digitado: 1025, valorCorrigido: 1025 },
    })
    expect(notaDoDigitado(densidade(), '1.025')).toEqual({ tipo: 'ponto', decimal: '1,025', milhar: '1025' })
  })

  it('o valor que o leitor deixou em dúvida nunca desempata: lido 250 ou 240.000, a pergunta é a mesma', () => {
    const lido250 = leucocitosEmMm3({ emDuvida: true, valorLido: 250, motivos: ['fora_da_faixa_plausivel'], decisao: null, valorQueEntra: null, faltaDecidir: true })
    const lido240mil = leucocitosEmMm3({ emDuvida: true, valorLido: 240_000, motivos: ['pagina_suspeita'], decisao: null, valorQueEntra: null, faltaDecidir: true })
    const pergunta = { tipo: 'perguntar', motivo: 'ponto', decimal: { digitado: 250, valorCorrigido: 250 }, milhar: { digitado: 250_000, valorCorrigido: 250_000 } }
    expect(avaliarDigitado(lido250, '250.000')).toEqual(pergunta)
    expect(avaliarDigitado(lido240mil, '250.000')).toEqual(pergunta)
    expect(avaliarDigitado(glicada({ valorLido: null, motivos: ['valor_nao_numerico'] }), '7.200')).toMatchObject({
      decimal: { digitado: 7.2 },
      milhar: { digitado: 7200 },
    })
  })

  it('a resposta escolhe a leitura: cada botão guarda a sua', () => {
    expect(avaliarDigitado(densidade(), '1.025', { confirmado: 1.025 })).toEqual(guardar(1.025, 1.025, true))
    expect(avaliarDigitado(densidade(), '1.025', { confirmado: 1025 })).toEqual(guardar(1025))
    // Outro número não responde a pergunta.
    expect(avaliarDigitado(densidade(), '1.025', { confirmado: 7 }).tipo).toBe('perguntar')
  })

  it('com a conta da unidade, cada leitura já diz o que vira em Exames', () => {
    expect(avaliarDigitado(plaquetas(), '323.000')).toEqual({
      tipo: 'perguntar',
      motivo: 'ponto',
      decimal: { digitado: 323, valorCorrigido: 323_000 },
      milhar: { digitado: 323_000, valorCorrigido: 323_000_000 },
    })
    expect(notaDoDigitado(plaquetas(), '323.000')).toEqual({ tipo: 'ponto', decimal: '323', milhar: '323000' })
  })

  it('dois grupos de milhar não deixam dúvida', () => {
    expect(avaliarDigitado(leucocitosEmMm3(), '1.250.000')).toEqual(guardar(1_250_000))
  })

  it('o ponto com três casas igual ao lido fora do plausível: uma pergunta só, e a escolha já basta', () => {
    expect(avaliarDigitado(glicada(), '51.000')).toMatchObject({ motivo: 'ponto', decimal: { digitado: 51 } })
    expect(avaliarDigitado(glicada(), '51.000', { confirmado: 51 })).toEqual(guardar(51, 51, true))
  })
})

describe('a unidade de Exames (I9) e a do papel sem conversão (C)', () => {
  it('reconhecido, com a unidade de Exames e a conta conhecida (ou a mesma unidade): campo, como sempre', () => {
    expect(formaDaDecisao(glicada())).toEqual({ tipo: 'campo', naUnidadeDoPapel: true })
    expect(formaDaDecisao(plaquetas())).toEqual({ tipo: 'campo', naUnidadeDoPapel: true })
    expect(formaDaDecisao(leucocitosEmMm3())).toEqual({ tipo: 'campo', naUnidadeDoPapel: true })
    // O papel sem unidade: há campo, e o rótulo não afirma que é o valor do laudo.
    expect(formaDaDecisao(glicada({ fatorDoPapel: null, impresso: { exame: null, valor: '5,1', unidade: null, referencia: null }, unidadeLida: null }))).toEqual({
      tipo: 'campo',
      naUnidadeDoPapel: false,
    })
  })

  it('o papel em outra unidade e sem a conta: sem campo, e nada digitado é aceito (seria guardado mil vezes menor)', () => {
    const forma = formaDaDecisao(plaquetasSemConta())
    expect(forma).toEqual({ tipo: 'sem_conversao', noLaudo: 'x10³/µL', emExames: '/mm³', convertido: null })
    expect(podeDigitar(plaquetasSemConta())).toBe(false)
    expect(avaliarDigitado(plaquetasSemConta(), '250')).toEqual({ tipo: 'sem_campo' })
    expect(notaDoDigitado(plaquetasSemConta(), '250')).toBeNull()
    expect(soSemGrafico(plaquetasSemConta())).toBe(true)
  })

  it('"Certo" só quando a tela sabe o número que o leitor converteu', () => {
    const comCerto = plaquetasSemConta({ decisoesPossiveis: ['certo', 'corrigido', 'nao_e_exame'] })
    // O modelo de hoje não diz o convertido antes da decisão: só sem gráfico.
    expect(formaDaDecisao(comCerto)).toMatchObject({ tipo: 'sem_conversao', convertido: null })
    // Com o convertido no item, "Certo" aparece.
    const comConvertido = { ...comCerto, valorConvertido: 353_000 } as ItemDaConferencia
    expect(formaDaDecisao(comConvertido)).toMatchObject({ tipo: 'sem_conversao', convertido: 353_000 })
    expect(soSemGrafico(comConvertido)).toBe(false)
    // Já decidido "certo", o número é o que entra.
    expect(valorConvertidoDe(plaquetasSemConta({ decisao: 'certo', valorQueEntra: 353_000 }))).toBe(353_000)
  })

  it('sem a unidade de Exames, ou sem o exame reconhecido: só guardar sem gráfico, e a linha não oferece "Mudar"', () => {
    const semUnidade = glicada({ fatorDoPapel: null, unidadeGuardada: null, unidadeDoCampo: null, decisao: 'nao_e_exame', faltaDecidir: false })
    expect(podeCorrigir(semUnidade)).toBe(false)
    expect(podeCorrigir(gama)).toBe(false)
    expect(resumoDaDecisao(semUnidade)).toEqual({
      titulo: 'Hemoglobina glicada: guardado sem gráfico.',
      detalhe: 'O leitor leu 51 %. A unidade deste exame em Exames não é conhecida.',
      curto: 'Hemoglobina glicada: sem gráfico.',
      podeMudar: false,
    })
  })

  it('a linha decidida do item sem conversão: sem gráfico, e "Mudar" só quando "Certo" também é possível', () => {
    const semGrafico = plaquetasSemConta({ decisao: 'nao_e_exame', faltaDecidir: false })
    expect(resumoDaDecisao(semGrafico)).toMatchObject({ titulo: 'Plaquetas: guardado sem gráfico.', podeMudar: false })
    const certo = plaquetasSemConta({ decisao: 'certo', valorQueEntra: 353_000, faltaDecidir: false, decisoesPossiveis: ['certo', 'corrigido', 'nao_e_exame'] })
    expect(resumoDaDecisao(certo)).toMatchObject({ titulo: 'Plaquetas: 353.000 /mm³.', podeMudar: true })
  })
})

describe('o que a tela mostra do valor', () => {
  it('o lido com a unidade, sem quebrar entre os dois', () => {
    expect(lidoNaTela(glicada())).toBe('51 %')
    expect(lidoNaTela(glicada({ valorLido: null, impresso: { exame: null, valor: '5,l', unidade: '%', referencia: null } }))).toBe('5,l %')
  })

  it('a referência impressa em uma linha, nunca interpretada', () => {
    expect(referenciaNaTela('Até 11 anos: 4,00 - 5,20\n12 a 17 anos: 4,10 - 5,50')).toBe('Até 11 anos: 4,00 - 5,20; 12 a 17 anos: 4,10 - 5,50')
    expect(referenciaNaTela(null)).toBeNull()
  })

  it('o nome curto tira o parêntese do fim', () => {
    expect(nomeCurto('Hemoglobina glicada (HbA1c)')).toBe('Hemoglobina glicada')
    expect(nomeCurto('GAMA GT')).toBe('GAMA GT')
  })
})

describe('a linha do valor decidido', () => {
  it('corrigido: o valor guardado e o que o leitor tinha lido', () => {
    const resumo = resumoDaDecisao(glicada({ decisao: 'corrigido', valorCorrigido: 5.1, faltaDecidir: false, valorQueEntra: 5.1 }))
    expect(resumo).toEqual({
      titulo: 'Hemoglobina glicada: 5,1 %.',
      detalhe: 'O leitor tinha lido 51 %.',
      curto: 'Hemoglobina glicada: 5,1 %.',
      podeMudar: true,
    })
  })

  it('igual ao lido diz isso, sem repetir o número', () => {
    const glicose = glicada({ nome: 'Glicose de jejum', valorLido: 82, unidadeLida: 'mg/dL', unidadeGuardada: 'mg/dL', unidadeDoCampo: 'mg/dL', casasDecimais: 0 })
    expect(resumoDaDecisao({ ...glicose, decisao: 'corrigido', valorCorrigido: 82 }).curto).toBe('Glicose de jejum, igual ao que o leitor leu.')
  })

  it('nome não reconhecido: guardado sem gráfico, sem "Mudar"', () => {
    const resumo = resumoDaDecisao({ ...gama, decisao: 'nao_e_exame', faltaDecidir: false })
    expect(resumo.titulo).toBe('GAMA GT: guardado sem gráfico.')
    expect(resumo.detalhe).toBe('O leitor leu 12 UI/L e não reconheceu o nome.')
    expect(resumo.podeMudar).toBe(false)
  })

  it('o grupo de decididos resume os dois primeiros', () => {
    const decididos = [
      glicada({ decisao: 'corrigido', valorCorrigido: 5.1 }),
      { ...gama, decisao: 'nao_e_exame' as const },
      glicada({ id: 'x', nome: 'Creatinina', decisao: 'nao_e_exame' }),
    ]
    expect(resumoDosDecididos(decididos)).toBe('Hemoglobina glicada: 5,1 %. GAMA GT: sem gráfico. E mais 1.')
  })
})

describe('o que falta para confirmar o laudo', () => {
  it('conta as decisões, o nome e a data', () => {
    expect(oQueFalta([{ tipo: 'decisoes', itens: ['a', 'b'] }], false)).toBe('Faltam 2 decisões')
    expect(oQueFalta([{ tipo: 'decisoes', itens: ['a'] }], false)).toBe('Falta 1 decisão')
    expect(oQueFalta([{ tipo: 'decisoes', itens: ['a', 'b'] }], true)).toBe('Faltam o nome e 2 valores')
    expect(oQueFalta([{ tipo: 'data_da_coleta', problema: 'vazia' }], false)).toBe('Falta a data da coleta')
    expect(oQueFalta([{ tipo: 'data_da_coleta', problema: 'vazia' }], false, true)).toBe('Falta a data')
    expect(oQueFalta([{ tipo: 'leitura_em_andamento' }], false)).toBe('A leitura ainda não terminou')
    expect(oQueFalta([], false)).toBeNull()
  })

  it('"Confirmar laudo" só liga quando o back aceitou cada decisão (C2, I3)', () => {
    const nada = { guardando: 0, naoGuardados: [], relendo: false, mudandoValor: false, mudandoData: false }
    expect(estadoDoConfirmar([], false, nada)).toEqual({ pode: true, motivo: null })
    // "Mudar" e Enter, e logo "Confirmar laudo": a decisão ainda viaja.
    expect(estadoDoConfirmar([], false, { ...nada, guardando: 1 })).toEqual({ pode: false, motivo: 'Guardando a decisão' })
    expect(estadoDoConfirmar([], false, { ...nada, mudandoValor: true })).toEqual({ pode: false, motivo: 'Guarde ou cancele a mudança' })
    expect(estadoDoConfirmar([], false, { ...nada, mudandoData: true })).toEqual({ pode: false, motivo: 'Guarde a data da coleta' })
    expect(estadoDoConfirmar([], false, { ...nada, mudandoData: true }, true)).toEqual({ pode: false, motivo: 'Guarde a data' })
    // O que o back recusaria vem antes.
    expect(estadoDoConfirmar([{ tipo: 'decisoes', itens: ['a'] }], false, { ...nada, guardando: 1 })).toEqual({ pode: false, motivo: 'Falta 1 decisão' })
  })

  it('a falha diz o nome do valor que não foi guardado, mesmo com a página fechada (F)', () => {
    const nada = { guardando: 0, naoGuardados: [], relendo: false, mudandoValor: false, mudandoData: false }
    expect(estadoDoConfirmar([], false, { ...nada, naoGuardados: ['Colesterol total'] })).toEqual({ pode: false, motivo: 'Não foi guardado: Colesterol total' })
    expect(estadoDoConfirmar([], false, { ...nada, naoGuardados: ['Colesterol total', 'Hemoglobina glicada'], guardando: 1 })).toEqual({
      pode: false,
      motivo: 'Não foram guardados: Colesterol total e Hemoglobina glicada',
    })
    expect(estadoDoConfirmar([], false, { ...nada, naoGuardados: ['A', 'B', 'C'] })).toEqual({ pode: false, motivo: '3 valores não foram guardados' })
  })

  it('o editor de um valor lido sem dúvida aberto trava o botão (E), e desistir de uma falha espera a nova leitura (J)', () => {
    const nada = { guardando: 0, naoGuardados: [], relendo: false, mudandoValor: false, mudandoData: false }
    expect(estadoDoConfirmar([], false, { ...nada, mudandoValor: true })).toMatchObject({ pode: false, motivo: 'Guarde ou cancele a mudança' })
    expect(estadoDoConfirmar([], false, { ...nada, relendo: true })).toEqual({ pode: false, motivo: 'Buscando o laudo de novo' })
  })

  it('o Enter segurado não aciona o controle seguinte (G)', () => {
    expect(ehEnterRepetido({ key: 'Enter', repeat: true })).toBe(true)
    expect(ehEnterRepetido({ key: 'Enter', repeat: false })).toBe(false)
    expect(ehEnterRepetido({ key: 'a', repeat: true })).toBe(false)
  })

  it('ligado, diz as páginas que fecha', () => {
    expect(oQueOConfirmarFecha(2, false)).toBe('As 2 páginas de uma vez.')
    expect(oQueOConfirmarFecha(2, true)).toBe('2 páginas')
    expect(oQueOConfirmarFecha(1, false)).toBeNull()
  })
})

describe('o que o leitor de tela ouve ao guardar (A3)', () => {
  it('o valor guardado e o que falta', () => {
    expect(anuncioDaDecisao(glicada(), 'corrigido', 5.1, 1)).toBe('Hemoglobina glicada: 5,1 % guardado. Falta 1 decisão.')
    expect(anuncioDaDecisao(gama, 'nao_e_exame', undefined, 0)).toBe('GAMA GT: guardado sem gráfico.')
    expect(anuncioDaDecisao(glicada(), 'nao_e_exame', undefined, 3)).toBe('Hemoglobina glicada: não é exame, guardado. Faltam 3 decisões.')
    expect(anuncioDaDecisao(plaquetas(), 'corrigido', 323_000, 0)).toBe('Plaquetas: 323.000 /mm³ guardado.')
    // Sem a conta da unidade, "não é exame" é guardar sem gráfico.
    expect(anuncioDaDecisao(plaquetas({ fatorDoPapel: null, unidadeDoCampo: '/mm³' }), 'nao_e_exame', undefined, 0)).toBe('Plaquetas: guardado sem gráfico.')
  })
})

describe('o documento', () => {
  it('o laudo de uma criança não abre no endereço de outra (I8)', () => {
    expect(ehDaCrianca({ childId: 'benicio' }, 'benicio')).toBe(true)
    expect(ehDaCrianca({ childId: 'leocadia' }, 'benicio')).toBe(false)
    // Sem a criança no documento (back de hoje), a tela confia no back.
    expect(ehDaCrianca({ childId: null }, 'benicio')).toBe(true)
  })

  it('"Mudar" no laudo da família só quando o documento diz que pode (I10)', () => {
    expect(podeMudarDepoisDaFamilia({ podeMudarDepoisDaFamilia: false })).toBe(false)
    expect(podeMudarDepoisDaFamilia({ podeMudarDepoisDaFamilia: true })).toBe(true)
  })

  it('descartar num back sem a rota (404 ou 405) é dito no lugar, não como erro', () => {
    expect(semRotaDeDescartar({ status: 404 })).toBe(true)
    expect(semRotaDeDescartar({ status: 405 })).toBe(true)
    expect(semRotaDeDescartar({ status: 503 })).toBe(false)
    expect(semRotaDeDescartar({ status: 0 })).toBe(false)
  })
})

describe('o laudo inteiro', () => {
  const conferencia = (paginas: Conferencia['paginas'], valoresQueEntram = 0): Conferencia => ({
    documentId: 'd',
    paginas,
    emDuvida: paginas.flatMap((p) => p.emDuvida),
    faltamDecidir: 0,
    daVez: null,
    dataDaColeta: { lida: '2024-03-19', situacao: 'aceitar', motivos: [], precisaInformar: false },
    nomeConfere: true,
    leituraTerminada: true,
    totalDeValores: 0,
    valoresQueEntram,
    valoresSemGrafico: 0,
  })

  it('diz o que entrou em Exames e o que ficou sem gráfico', () => {
    const c = conferencia(
      [{ numero: 1, estado: 'pronta', confirmada: true, emDuvida: [glicada({ decisao: 'corrigido' }), { ...gama, decisao: 'nao_e_exame' }], semDuvida: [], faltamDecidir: 0 }],
      22,
    )
    expect(oQueEntrou(c)).toEqual({ emExames: 22, semGrafico: ['GAMA GT'] })
  })

  it('reconhece a página inteira em dúvida', () => {
    const itens = Array.from({ length: 17 }, (_, i) => glicada({ id: String(i) }))
    expect(paginaInteiraEmDuvida(conferencia([{ numero: 1, estado: 'pronta', confirmada: false, emDuvida: itens, semDuvida: [], faltamDecidir: 17 }]))).toBe(1)
    expect(paginaInteiraEmDuvida(conferencia([{ numero: 1, estado: 'pronta', confirmada: false, emDuvida: [glicada()], semDuvida: [glicada()], faltamDecidir: 1 }]))).toBeNull()
  })
})

describe('como a tela escreve o arquivo, a hora e o laboratório', () => {
  it('o tamanho do arquivo', () => {
    expect(tamanhoDoArquivo(421_888)).toBe('412 KB')
    expect(tamanhoDoArquivo(63 * 1024 * 1024)).toBe('63 MB')
    expect(tamanhoDoArquivo(1.2 * 1024 * 1024)).toBe('1,2 MB')
    expect(tamanhoDoArquivo(10)).toBe('1 KB')
  })

  it('a hora do envio, perto de hoje', () => {
    const agora = new Date(2026, 10, 28, 15, 0)
    expect(quando(new Date(2026, 10, 28, 14, 32).toISOString(), agora)).toBe('hoje às 14:32')
    expect(quando(new Date(2026, 10, 27, 9, 5).toISOString(), agora)).toBe('ontem às 09:05')
    expect(quando(new Date(2026, 10, 20, 9, 5).toISOString(), agora)).toBe('em 20/11/2026 às 09:05')
    expect(diaDaConferencia(new Date(2026, 10, 28, 9).toISOString(), agora)).toBe('hoje, 28/11/2026')
  })

  it('o laboratório no título e no telefone', () => {
    expect(laboratorioNoTitulo('Laboratório Quelvara de Análises Clínicas')).toBe('Laboratório Quelvara')
    expect(laboratorioNoTitulo('Lumeral Medicina Diagnóstica')).toBe('Lumeral Medicina Diagnóstica')
    expect(laboratorioCurto('Laboratório Quelvara de Análises Clínicas')).toBe('Quelvara')
    expect(laboratorioCurto('Lumeral Medicina Diagnóstica')).toBe('Lumeral')
  })
})
