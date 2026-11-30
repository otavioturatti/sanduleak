// Os adaptadores com as respostas do back da dev (d4f1cdb) e do back da demonstração (origin/arthur-correcoes-back),
// tiradas do código de cada um (LinhaDoTempo.cs, ConsultarDocumento.cs, SerieDoExame.cs, LeiturasDoDocumento.cs).
// O que se confere: o modelo não afirma o que o back não disse, e as bandeiras que o back calcula sem olhar o estado
// valem só quando a rota delas aceitaria. Dados fictícios.
import { describe, expect, it } from 'vitest'
import type * as e from '../../../contrato/esquemas.ts'
import type { Eu, ExameDaLista } from '../modelos.ts'
import { contextoVazio, type ContextoDoAdaptador } from './comum.ts'
import { adaptarConferencia, examesSemUnidade, unidadeGuardadaDe, valorParaGuardar } from './conferencia.ts'
import { adaptarSerie, comPontosDaSerie } from './exames.ts'
import { adaptarDocumento, adaptarLinhaDoTempo, adaptarRegistro } from './linha.ts'

const FAMILIA = '01926a00-0000-7000-8000-000000000001'
const MEDICA = '01926a00-0000-7000-8000-000000000002'
const DOC = '01926a00-0000-7000-8000-0000000000d2'

const EU_FAMILIA: Eu = { id: FAMILIA, nome: null, tipoDeConta: 'responsavel', verificado: false }
const EU_MEDICA: Eu = { id: MEDICA, nome: 'Dra. Iolanda Ferraz Quintal', tipoDeConta: 'profissional', verificado: true }
/** Com GET /me (desde d4f1cdb) e sem a rota de pessoas (LACUNA): sabe quem é, não sabe nomes dos outros. */
const FAMILIA_DEV: ContextoDoAdaptador = { eu: EU_FAMILIA, perfil: 'responsavel', pessoas: [] }
const MEDICA_DEV: ContextoDoAdaptador = { eu: EU_MEDICA, perfil: 'profissional_tudo', pessoas: [] }

/** O laudo da família, conferido por ela, como o back da dev manda na linha do tempo (sem `conferencias`). */
const CONFERIDO_DA_FAMILIA: e.Registro = {
  tipo: 'exame',
  status: 'conferido',
  data: '2023-10-19T12:10:00.000Z',
  autor: FAMILIA,
  verificado: false,
  documentId: DOC,
  dataInformada: null,
  tipoInformado: null,
  origem: 'familia',
  laboratorio: 'Laboratório Quelvara de Análises Clínicas',
  dataColeta: '2023-10-17',
  podeConferir: true,
  recusa: null,
}

describe('linha do tempo do back da dev', () => {
  it('laudo da família conferido: não afirma que um profissional conferiu (nem que não)', () => {
    const r = adaptarRegistro(CONFERIDO_DA_FAMILIA, FAMILIA_DEV)
    // Com `semConferenciaDoMedico` falso a tela dizia "Conferido pela família e por um profissional": falso.
    expect(r.semConferenciaDoMedico).toBeNull()
    expect(r.semConferenciaDoMedico).not.toBe(false)
    expect(r.conferidoPor).toEqual([])
    expect(r.selos).toEqual(['conferido', 'enviado_pela_familia'])
    expect(r).toMatchObject({ titulo: 'Laudo de exames, Laboratório Quelvara', origem: 'familia', situacao: 'conferido' })
    expect(r.enviadoPor).toMatchObject({ id: FAMILIA, ehVoce: true, grupo: 'familia' })
  })

  it('"pode conferir" do back vale só com o laudo aguardando; "espera por você" só com a leitura terminada', () => {
    const conferido = adaptarRegistro(CONFERIDO_DA_FAMILIA, FAMILIA_DEV)
    expect([conferido.podeConferir, conferido.esperaPorVoce]).toEqual([false, false])

    const aguardando: e.Registro = { ...CONFERIDO_DA_FAMILIA, tipo: 'documento', status: 'aguardando', autor: null }
    const semSaber = adaptarRegistro(aguardando, FAMILIA_DEV)
    // "aguardando" pode ser leitura em andamento: a tela oferece abrir, mas não diz que falta a pessoa confirmar.
    expect([semSaber.situacao, semSaber.podeConferir, semSaber.esperaPorVoce]).toEqual(['aguardando', true, false])

    const lido = adaptarRegistro({ ...aguardando, statusDoDocumento: 'aguardando_conferencia' }, FAMILIA_DEV)
    expect([lido.podeConferir, lido.esperaPorVoce]).toEqual([true, true])
    const lendo = adaptarRegistro({ ...aguardando, statusDoDocumento: 'lendo' }, FAMILIA_DEV)
    expect([lendo.situacao, lendo.podeConferir, lendo.esperaPorVoce]).toEqual(['lendo', false, false])
    expect(adaptarLinhaDoTempo([{ items: [aguardando, CONFERIDO_DA_FAMILIA], nextCursor: null }], FAMILIA_DEV).esperamPorVoce).toEqual([])
  })

  it('a coleta do cabeçalho não vira data do documento: pode estar "para confirmar"', () => {
    const r = adaptarRegistro(CONFERIDO_DA_FAMILIA, FAMILIA_DEV)
    expect([r.dataDoDocumento, r.dataNoFio]).toEqual([null, r.dataNoFio])
    expect(r.dataNoFio).toMatch(/^2023-10-(19|20)$/)
  })

  it('origem nula (o back declara string?) não derruba nada; recusado não abre nem baixa', () => {
    const semOrigem = adaptarRegistro({ ...CONFERIDO_DA_FAMILIA, origem: null }, FAMILIA_DEV)
    expect([semOrigem.origem, semOrigem.semConferenciaDoMedico]).toEqual([null, null])
    const recusado = adaptarRegistro(
      { ...CONFERIDO_DA_FAMILIA, tipo: 'documento', status: 'recusado', recusa: 'senha_de_abertura', laboratorio: null },
      FAMILIA_DEV,
    )
    expect(recusado).toMatchObject({ situacao: 'recusado', recusa: 'senha_de_abertura', podeAbrir: false, podeBaixar: false, podeConferir: false })
  })

  it('página do registro sem a resposta do back: "não" só quando se sabe', () => {
    // A médica ("próprio ou liberado") abre o laudo da família, e tenta o de outro profissional (a família pode ter liberado).
    expect(adaptarRegistro({ ...CONFERIDO_DA_FAMILIA, podeConferir: false }, MEDICA_DEV).podeAbrir).toBe(true)
    expect(adaptarRegistro({ ...CONFERIDO_DA_FAMILIA, origem: 'profissional', autor: FAMILIA, podeConferir: false }, MEDICA_DEV).podeAbrir).toBe(true)
    // O essencial ("só os próprios") com o laudo sabidamente de outra pessoa: não; sem saber de quem é: tenta.
    const essencial: ContextoDoAdaptador = { eu: EU_MEDICA, perfil: 'profissional_essencial', pessoas: [] }
    expect(adaptarRegistro({ ...CONFERIDO_DA_FAMILIA, podeConferir: false }, essencial).podeAbrir).toBe(false)
    expect(adaptarRegistro({ ...CONFERIDO_DA_FAMILIA, podeConferir: false }, { ...essencial, eu: { ...EU_MEDICA, id: null } }).podeAbrir).toBe(true)
    // A escola, nunca.
    expect(adaptarRegistro(CONFERIDO_DA_FAMILIA, { ...FAMILIA_DEV, perfil: 'escola' }).podeAbrir).toBe(false)
  })

  it('"pode esperar por você": o laudo aguardando de quem olha, sem saber se a leitura terminou', () => {
    const aguardando: e.Registro = { ...CONFERIDO_DA_FAMILIA, tipo: 'documento', status: 'aguardando', autor: null }
    expect(adaptarRegistro(aguardando, FAMILIA_DEV)).toMatchObject({ esperaPorVoce: false, podeEsperarPorVoce: true })
    expect(adaptarRegistro({ ...aguardando, statusDoDocumento: 'aguardando_conferencia' }, FAMILIA_DEV)).toMatchObject({
      esperaPorVoce: true,
      podeEsperarPorVoce: false,
    })
    expect(adaptarRegistro({ ...aguardando, podeConferir: false }, FAMILIA_DEV).podeEsperarPorVoce).toBe(false)
    expect(adaptarRegistro(CONFERIDO_DA_FAMILIA, FAMILIA_DEV).podeEsperarPorVoce).toBe(false)
    // Back da demonstração (sem `podeConferir`): só o documento enviado por esta aba é sabidamente de quem olha.
    const { podeConferir: _p, origem: _o, laboratorio: _l, dataColeta: _d, recusa: _r, ...daDemonstracao } = aguardando
    expect(adaptarRegistro(daDemonstracao, FAMILIA_DEV).podeEsperarPorVoce).toBe(false)
    expect(adaptarRegistro(daDemonstracao, { ...FAMILIA_DEV, enviadosNestaAba: new Set([DOC]) }).podeEsperarPorVoce).toBe(true)
  })
})

const DOCUMENTO_DEV: e.Documento = {
  documentId: DOC,
  status: 'conferido',
  recusa: null,
  totalDePaginas: 1,
  paginas: [{ numero: 1, estado: 'pronta', confirmada: true }],
  cabecalho: { laboratorio: 'Laboratório Quelvara de Análises Clínicas', dataColeta: '2023-10-17', situacaoDataColeta: 'aceitar', dataLiberacao: null },
  enviadoEm: '2023-10-19T12:00:00.000Z',
  origem: 'familia',
  podeConferir: true,
  podeAbrir: true,
  podeBaixar: true,
  podeDescartar: true,
  enviadoPorVoce: true,
}

describe('documento do back da dev', () => {
  it('as bandeiras que não olham o estado: conferido não confere nem descarta; recusado não baixa', () => {
    const conferido = adaptarDocumento(DOCUMENTO_DEV, FAMILIA_DEV)
    expect(conferido).toMatchObject({ podeConferir: false, podeDescartar: false, podeAbrir: true, podeBaixar: true, semConferenciaDoMedico: null })
    const recusado = adaptarDocumento({ ...DOCUMENTO_DEV, status: 'recusado', recusa: 'nao_abriu', paginas: [], cabecalho: null }, FAMILIA_DEV)
    expect([recusado.podeBaixar, recusado.podeDescartar]).toEqual([false, false])
    const aguardando = { ...DOCUMENTO_DEV, status: 'aguardando_conferencia' as const, paginas: [{ numero: 1, estado: 'pronta' as const, confirmada: false }] }
    expect(adaptarDocumento(aguardando, FAMILIA_DEV)).toMatchObject({ podeConferir: true, podeDescartar: true })
    // Página já confirmada (confirmação página a página que parou no meio): o back recusaria com 409.
    const meio = { ...aguardando, paginas: [{ numero: 1, estado: 'pronta' as const, confirmada: true }, { numero: 2, estado: 'pronta' as const, confirmada: false }] }
    expect(adaptarDocumento(meio, FAMILIA_DEV).podeDescartar).toBe(false)
  })

  it('a médica nível tudo abre a página do laudo da família, embora o back diga que não', () => {
    const daMedica = adaptarDocumento({ ...DOCUMENTO_DEV, podeConferir: false, podeAbrir: false, podeBaixar: false, podeDescartar: false, enviadoPorVoce: false }, MEDICA_DEV)
    expect([daMedica.podeAbrir, daMedica.podeBaixar]).toEqual([true, false])
    // Sem saber o perfil (lista ainda não carregada), vale o que o back disse.
    expect(adaptarDocumento({ ...DOCUMENTO_DEV, podeAbrir: false, podeConferir: false, enviadoPorVoce: false }, contextoVazio()).podeAbrir).toBe(false)
  })

  it('a criança do documento e a mudança depois da família: só quando o back diz (LACUNA)', () => {
    const vivo = adaptarDocumento(DOCUMENTO_DEV, MEDICA_DEV)
    // Os dois backs vivos não dizem a criança e recusam a mudança da médica (404 antes de validar, 409 depois).
    expect([vivo.childId, vivo.podeMudarDepoisDaFamilia]).toEqual([null, false])
    const corrigido = adaptarDocumento({ ...DOCUMENTO_DEV, childId: '01926a00-0000-7000-8000-0000000000c1', podeMudarDepoisDaFamilia: true }, MEDICA_DEV)
    expect([corrigido.childId, corrigido.podeMudarDepoisDaFamilia]).toEqual(['01926a00-0000-7000-8000-0000000000c1', true])
  })

  it('back da demonstração: quem enviou por esta aba é "você" e vê o papel; sem saber, tenta (achado 3)', () => {
    const { origem: _o, podeConferir: _c, podeAbrir: _a, podeBaixar: _b, podeDescartar: _d, enviadoPorVoce: _v, ...semBandeiras } = DOCUMENTO_DEV
    const lendo = { ...semBandeiras, status: 'lendo' as const }
    const daAba = adaptarDocumento(lendo, { ...MEDICA_DEV, enviadosNestaAba: new Set([DOC]) })
    expect([daAba.enviadoPorVoce, daAba.podeAbrir]).toEqual([true, true])
    // Sem a prova desta aba: a médica tenta; o essencial também (pode ser dele); a escola nunca.
    expect(adaptarDocumento(lendo, MEDICA_DEV)).toMatchObject({ enviadoPorVoce: false, podeAbrir: true })
    expect(adaptarDocumento(lendo, { ...MEDICA_DEV, perfil: 'profissional_essencial' }).podeAbrir).toBe(true)
    expect(adaptarDocumento(lendo, { ...MEDICA_DEV, perfil: 'escola' }).podeAbrir).toBe(false)
    // Quando o back diz "não" (laudo de outro profissional, back da dev), vale o "não".
    const deOutro = adaptarDocumento({ ...DOCUMENTO_DEV, origem: 'profissional', podeAbrir: false, enviadoPorVoce: false, podeConferir: false }, MEDICA_DEV)
    expect(deOutro.podeAbrir).toBe(false)
  })

  it('back da demonstração (sem as bandeiras): nada de descartar; conferir por tentativa só aguardando', () => {
    const { origem: _o, podeConferir: _c, podeAbrir: _a, podeBaixar: _b, podeDescartar: _d, enviadoPorVoce: _v, ...semBandeiras } = DOCUMENTO_DEV
    const aguardando = adaptarDocumento({ ...semBandeiras, status: 'aguardando_conferencia', paginas: [{ numero: 1, estado: 'pronta', confirmada: false }] }, FAMILIA_DEV)
    expect(aguardando).toMatchObject({ podeDescartar: false, podeConferir: true, origem: null, enviadoPorVoce: false })
  })
})

describe('lista de exames no back que não manda os pontos (o da demonstração)', () => {
  const ponto = (dataColeta: string, valor: number | null): e.Ponto => ({ dataColeta, valor, laboratorio: null, referencia: null, documentId: DOC })
  const daLista: ExameDaLista = {
    id: 'hemoglobina_glicada',
    nome: 'Hemoglobina glicada (HbA1c)',
    grupo: null,
    unidade: '%',
    casasDecimais: null,
    ultimo: { dataColeta: '2024-08-12', valor: 5.4 },
    coletas: null,
    pontos: null,
  }
  const serie: e.Serie = {
    exameId: 'hemoglobina_glicada',
    nome: null,
    unidade: '%',
    casasDecimais: 1,
    pontos: [ponto('2023-04-11', 5.2), ponto('2023-10-17', null), ponto('2024-08-12', 5.4)],
  }

  it('os pontos do gráfico pequeno saem da série do exame; ponto sem valor fica fora', () => {
    const exame = comPontosDaSerie(daLista, serie)
    expect(exame.pontos).toEqual([
      { dataColeta: '2023-04-11', valor: 5.2 },
      { dataColeta: '2024-08-12', valor: 5.4 },
    ])
    expect(exame.coletas).toBe(2)
    expect(exame.casasDecimais).toBe(1)
    expect(exame.ultimo).toEqual(daLista.ultimo)
  })

  it('o que a lista já trazia vale mais que o que se deduz da série', () => {
    const exame = comPontosDaSerie({ ...daLista, coletas: 3, casasDecimais: 2 }, serie)
    expect(exame.coletas).toBe(3)
    expect(exame.casasDecimais).toBe(2)
  })
})

describe('série do back da dev', () => {
  it('ponto sem valor fica fora do gráfico e das referências, sem levar os outros', () => {
    const base: e.Ponto = { dataColeta: '2023-10-17', valor: 5, laboratorio: null, referencia: '4,0 a 5,6 %', documentId: DOC, enviadoPor: FAMILIA }
    const serie = adaptarSerie(
      { exameId: 'hemoglobina_glicada', nome: null, unidade: '%', casasDecimais: 1, pontos: [base, { ...base, dataColeta: '2024-03-19', valor: null, referencia: 'outra' }] },
      FAMILIA_DEV,
    )
    expect(serie.pontos.map((p) => [p.dataColeta, p.valor])).toEqual([['2023-10-17', 5]])
    expect(serie.referencias).toEqual(['4,0 a 5,6 %'])
  })

  it('a médica abre o laudo da família pelo ponto, sem a origem (achado 10); o essencial não abre o de outra pessoa', () => {
    const daFamilia: e.Ponto = { dataColeta: '2023-10-17', valor: 5, laboratorio: null, referencia: null, documentId: DOC, enviadoPor: FAMILIA }
    const serie = (ctx: ContextoDoAdaptador) =>
      adaptarSerie({ exameId: 'hemoglobina_glicada', nome: null, unidade: '%', casasDecimais: 1, pontos: [daFamilia] }, ctx).pontos[0]
    expect(serie(MEDICA_DEV)?.podeVerLaudo).toBe(true)
    expect(serie({ ...MEDICA_DEV, perfil: 'profissional_essencial' })?.podeVerLaudo).toBe(false)
    expect(serie({ ...MEDICA_DEV, eu: { ...EU_MEDICA, id: null }, perfil: 'profissional_essencial' })?.podeVerLaudo).toBe(true)
  })

  it('quem enviou cada ponto: "você" com o /me; sem conferências, nada afirmado', () => {
    const ponto: e.Ponto = { dataColeta: '2023-10-17', valor: 5, laboratorio: null, referencia: '4,0 a 5,6 %', documentId: DOC, enviadoPor: FAMILIA }
    const serie = adaptarSerie({ exameId: 'hemoglobina_glicada', nome: 'Hemoglobina glicada (HbA1c)', unidade: '%', casasDecimais: 1, pontos: [ponto] }, FAMILIA_DEV)
    expect(serie.pontos[0]?.enviadoPor).toMatchObject({ id: FAMILIA, ehVoce: true })
    expect(serie.pontos[0]).toMatchObject({ podeVerLaudo: true, podeBaixar: true, semConferenciaDoMedico: null })
  })
})

function leitura(campos: Partial<e.Leitura>): e.Leitura {
  return {
    readingId: '01926a00-0000-7000-8000-0000000000f1',
    ordem: 1,
    impresso: { exame: 'HEMOGLOBINA GLICADA (HbA1c)', valor: '5,1', unidade: '%', referencia: '4,0 a 5,6 %' },
    exameId: 'hemoglobina_glicada',
    exameNome: 'Hemoglobina glicada (HbA1c)',
    valor: 51,
    unidade: '%',
    valorPadrao: null,
    unidadePadrao: null,
    situacao: 'confirmar',
    motivos: ['fora_da_faixa_plausivel'],
    decisao: null,
    valorCorrigido: null,
    ...campos,
  }
}

function leituras(itens: e.Leitura[], confirmada = false): e.Leituras {
  return { nomeConfere: true, dataColeta: { valor: '2024-03-19', situacao: 'aceitar', motivos: [] }, paginas: [{ numero: 1, estado: 'pronta', confirmada, itens }] }
}

describe('a unidade guardada nos três backs', () => {
  it('back da dev: o item barrado vem sem unidade; a do catálogo (pela série do exame) preenche', () => {
    const bruto = leituras([leitura({})])
    expect(examesSemUnidade(bruto)).toEqual(['hemoglobina_glicada'])
    expect(examesSemUnidade(leituras([leitura({})], true))).toEqual([])
    expect(examesSemUnidade(leituras([leitura({ exameId: null })]))).toEqual([])

    const sem = adaptarConferencia(DOC, bruto).emDuvida[0]
    expect([sem?.unidadeGuardada, sem?.fatorDoPapel]).toEqual([null, null])
    const com = adaptarConferencia(DOC, bruto, contextoVazio(), { hemoglobina_glicada: '%' }).emDuvida[0]
    expect(com).toMatchObject({ unidadeGuardada: '%', unidadeDoCampo: '%', fatorDoPapel: 1 })
    expect(valorParaGuardar(com!, 5.1)).toBe(5.1)
  })

  it('unidade impressa diferente da do catálogo: sem fator conhecido, a pessoa digita já na unidade guardada', () => {
    const plaquetas = leitura({ exameId: 'plaquetas', impresso: { exame: 'PLAQUETAS', valor: '323', unidade: 'x10³/µL', referencia: null }, valor: 353, unidade: 'x10³/µL' })
    const item = adaptarConferencia(DOC, leituras([plaquetas]), contextoVazio(), { plaquetas: '/mm³' }).emDuvida[0]
    expect(item).toMatchObject({ unidadeGuardada: '/mm³', unidadeDoCampo: '/mm³', fatorDoPapel: null })
    expect(valorParaGuardar(item!, 323000)).toBe(323000)
  })

  it('back da demonstração (R4-1): a unidade do item vale, sem buscar nada', () => {
    const item = leitura({ unidadePadrao: '%' })
    expect(examesSemUnidade(leituras([item]))).toEqual([])
    expect(unidadeGuardadaDe(item, { hemoglobina_glicada: 'outra' })).toBe('%')
    expect(adaptarConferencia(DOC, leituras([item])).emDuvida[0]?.unidadeGuardada).toBe('%')
  })
})
