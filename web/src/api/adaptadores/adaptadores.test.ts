// Cada adaptador com um exemplo de cada back vivo e do corrigido. "Back de hoje" nos nomes abaixo é a forma de 608967d,
// a mesma do back da demonstração (origin/arthur-correcoes-back): sem nenhum campo de d4f1cdb. O back da dev (d4f1cdb)
// tem o bloco próprio, no fim. Os dados são fictícios.
import { describe, expect, it } from 'vitest'
import type * as e from '../../../contrato/esquemas.ts'
import type { Eu, Pessoa } from '../modelos.ts'
import { NINGUEM, contextoVazio, type ContextoDoAdaptador } from './comum.ts'
import { adaptarConferencia, faltaParaConfirmarOLaudo, valorParaGuardar } from './conferencia.ts'
import { adaptarAvisos, adaptarObservacoes, adaptarSobre, adaptarVisaoDaEscola, separarLinhas } from './escola.ts'
import { adaptarExames, adaptarSerie } from './exames.ts'
import { adaptarDocumento, adaptarLinhaDoTempo, adaptarRegistro } from './linha.ts'
import { adaptarCriancas, adaptarEu, adaptarPessoas } from './quem.ts'

const FAMILIA = '01926a00-0000-7000-8000-000000000001'
const MEDICA = '01926a00-0000-7000-8000-000000000002'
const ESCOLA = '01926a00-0000-7000-8000-000000000004'
const CRIANCA = '01926a00-0000-7000-8000-0000000000c1'
const DOC = '01926a00-0000-7000-8000-0000000000d2'
const LEITURA = '01926a00-0000-7000-8000-0000000000f1'

const EU_MEDICA: Eu = { id: MEDICA, nome: 'Dra. Iolanda Ferraz Quintal', tipoDeConta: 'profissional', verificado: true }

const PESSOAS: Pessoa[] = [
  { id: FAMILIA, nome: null, grupo: 'familia', papel: 'responsavel', nivel: null, conselho: null, verificado: false, ativo: true, ehVoce: false },
  { id: MEDICA, nome: 'Dra. Iolanda Ferraz Quintal', grupo: 'saude', papel: 'profissional', nivel: null, conselho: 'CRM', verificado: true, ativo: true, ehVoce: true },
  { id: ESCOLA, nome: 'Escola Girassol de Exemplo', grupo: 'escola', papel: 'escola', nivel: null, conselho: null, verificado: false, ativo: true, ehVoce: false },
]

/** A médica no back corrigido: sabe quem é e quem cuida. */
const MEDICA_CORRIGIDO: ContextoDoAdaptador = { eu: EU_MEDICA, perfil: 'profissional_tudo', pessoas: PESSOAS }
/** A médica no back de hoje: só o perfil, que vem da lista de crianças. */
const MEDICA_HOJE = contextoVazio('profissional_tudo')

describe('quem usa, crianças e pessoas', () => {
  it('eu: back de hoje (sem a rota) é ninguém; back corrigido traz id, nome, tipo e selo', () => {
    expect(adaptarEu(null)).toEqual(NINGUEM)
    expect(adaptarEu({ userId: MEDICA, tipoDeConta: 'profissional', nome: 'Dra. Iolanda Ferraz Quintal', verificado: true })).toEqual(EU_MEDICA)
  })

  it('crianças: back de hoje sem nascimento nem pendência, em ordem alfabética; corrigido com quem espera primeiro', () => {
    const hoje: e.Crianca[] = [
      { childId: CRIANCA, nome: 'Vitório Anseles Purdan', perfil: 'profissional_essencial', nivel: 'essencial', vinculo: null },
      { childId: DOC, nome: 'Benício Pedrassi Ervedal', perfil: 'profissional_tudo', nivel: 'tudo', vinculo: null },
    ]
    const deHoje = adaptarCriancas(hoje)
    expect(deHoje.map((c) => [c.nome, c.nascimento, c.laudosAConferir, c.meuGrupo])).toEqual([
      ['Benício Pedrassi Ervedal', null, null, 'saude'],
      ['Vitório Anseles Purdan', null, null, 'saude'],
    ])
    expect(deHoje[1]?.pode).toMatchObject({ verExames: false, enviarDocumento: true, verEscola: false })

    const corrigido = adaptarCriancas([
      { ...hoje[1]!, dataNascimento: '2017-08-31', laudosAConferir: 1 },
      { ...hoje[0]!, nome: 'Leocádia Morvante Isquel', dataNascimento: '2016-02-14', laudosAConferir: 2 },
      { childId: ESCOLA, nome: 'Cassiana Fervel Ostrino', perfil: 'escola', nivel: 'essencial', vinculo: null, laudosAConferir: 0 },
    ])
    expect(corrigido.map((c) => [c.nome, c.laudosAConferir])).toEqual([
      ['Leocádia Morvante Isquel', 2],
      ['Benício Pedrassi Ervedal', 1],
      ['Cassiana Fervel Ostrino', 0],
    ])
    expect(corrigido[1]?.nascimento).toBe('2017-08-31')
    expect(corrigido[2]?.pode).toMatchObject({ verExames: false, verEscola: true, escreverObservacao: true, enviarDocumento: false })
  })

  it('pessoas: back de hoje só sabe a estrela de quem usa; corrigido acende, apresenta e apaga cada uma', () => {
    expect(adaptarPessoas(null, 'saude')).toEqual({
      conhecidas: false,
      pessoas: [],
      estrelas: { familia: 'presente', saude: 'acesa', escola: 'apagada' },
    })
    const corrigido = adaptarPessoas(
      {
        items: [
          { userId: FAMILIA, nome: null, tipoDeConta: 'responsavel', papel: 'responsavel', nivel: null, conselho: null, verificado: false, ativo: true, eu: true },
          { userId: MEDICA, nome: null, tipoDeConta: 'profissional', papel: 'profissional', nivel: 'tudo', conselho: null, verificado: true, ativo: false, eu: false },
        ],
      },
      'familia',
    )
    expect(corrigido.estrelas).toEqual({ familia: 'acesa', saude: 'apagada', escola: 'apagada' })
    expect(corrigido.pessoas.map((p) => [p.grupo, p.ehVoce, p.ativo])).toEqual([
      ['familia', true, true],
      ['saude', false, false],
    ])
  })
})

const REGISTRO_HOJE: e.Registro = {
  tipo: 'exame',
  status: 'conferido',
  data: '2026-11-27T02:31:28.982695+00:00',
  autor: FAMILIA,
  verificado: false,
  documentId: DOC,
  dataInformada: null,
  tipoInformado: null,
}

const REGISTRO_CORRIGIDO: e.Registro = {
  ...REGISTRO_HOJE,
  data: '2023-10-19T12:10:00.000Z',
  statusDoDocumento: 'conferido',
  laboratorio: 'Laboratório Quelvara de Análises Clínicas',
  dataColeta: '2023-10-17',
  itensAConferir: null,
  podeAbrir: true,
  podeBaixar: false,
  origem: 'familia',
  dataDoDocumento: '2023-10-17',
  enviadoPorVoce: false,
  podeConferir: false,
  podeConferirTambem: true,
  conferencias: [{ userId: FAMILIA, origem: 'familia', em: '2023-10-19T12:10:00.000Z' }],
  recusa: null,
  miniatura: 'data:image/png;base64,iVBORw0KGgo=',
}

describe('linha do tempo e documento', () => {
  it('registro do back de hoje: título genérico, dia de entrada no fio, ninguém é "você", nada de miniatura', () => {
    const r = adaptarRegistro(REGISTRO_HOJE, MEDICA_HOJE)
    expect(r).toMatchObject({
      tipo: 'laudo',
      titulo: 'Laudo de exames',
      situacao: 'conferido',
      dataDoDocumento: null,
      laboratorio: null,
      origem: null,
      valoresAConferir: null,
      podeConferir: false,
      podeConferirTambem: false,
      esperaPorVoce: false,
      podeEsperarPorVoce: false,
      // Sem a resposta do back e sem saber quem enviou, a médica ("próprio ou liberado") tenta a página.
      podeAbrir: true,
      podeBaixar: false,
      miniatura: null,
      // Sem origem nem conferências, o back não disse nada sobre quem conferiu: nulo, não falso.
      semConferenciaDoMedico: null,
      selos: ['conferido'],
    })
    expect(r.dataNoFio).toMatch(/^2026-11-2[67]$/)
    expect(r.enviadoPor).toEqual({ id: FAMILIA, nome: null, ehVoce: false, verificado: false, grupo: null })
  })

  it('registro do back corrigido: laboratório, data do documento, família sem conferência do médico, espera a médica', () => {
    const r = adaptarRegistro(REGISTRO_CORRIGIDO, MEDICA_CORRIGIDO)
    expect(r).toMatchObject({
      titulo: 'Laudo de exames, Laboratório Quelvara',
      dataDoDocumento: '2023-10-17',
      dataNoFio: '2023-10-17',
      origem: 'familia',
      podeConferirTambem: true,
      esperaPorVoce: true,
      podeAbrir: true,
      miniatura: 'data:image/png;base64,iVBORw0KGgo=',
      semConferenciaDoMedico: true,
      selos: ['conferido', 'enviado_pela_familia', 'sem_conferencia_do_medico'],
    })
    expect(r.enviadoPor).toMatchObject({ id: FAMILIA, ehVoce: false, grupo: 'familia' })
    expect(r.conferidoPor.map((c) => c.grupo)).toEqual(['familia'])

    const dela = adaptarRegistro(
      { ...REGISTRO_CORRIGIDO, autor: null, status: 'aguardando', statusDoDocumento: 'aguardando_conferencia', origem: 'profissional', enviadoPorVoce: true, podeConferir: true, podeConferirTambem: false, itensAConferir: 2, conferencias: [] },
      MEDICA_CORRIGIDO,
    )
    expect(dela).toMatchObject({ situacao: 'aguardando', valoresAConferir: 2, esperaPorVoce: true, selos: ['aguardando_confirmacao', 'verificado'] })
    expect(dela.enviadoPor).toMatchObject({ id: MEDICA, nome: 'Dra. Iolanda Ferraz Quintal', ehVoce: true, verificado: true })
    const lendo = adaptarRegistro({ ...REGISTRO_CORRIGIDO, status: 'aguardando', statusDoDocumento: 'lendo', dataDoDocumento: null }, MEDICA_CORRIGIDO)
    expect([lendo.situacao, lendo.selos[0]]).toEqual(['lendo', 'enviado_pela_familia'])
    const recusado = adaptarRegistro({ ...REGISTRO_CORRIGIDO, tipo: 'documento', status: 'recusado', recusa: 'senha_de_abertura', laboratorio: null, dataDoDocumento: null }, MEDICA_CORRIGIDO)
    expect([recusado.situacao, recusado.recusa, recusado.titulo]).toEqual(['recusado', 'senha_de_abertura', 'Documento enviado'])
  })

  it('registro à mão: o tipo informado é o título e a data informada é a do documento, nos dois backs', () => {
    const manual: e.Registro = { ...REGISTRO_HOJE, tipo: 'manual', status: 'sem_leitura_automatica', dataInformada: '2025-09-05', tipoInformado: 'Relatório de fonoaudiologia' }
    expect(adaptarRegistro(manual, MEDICA_HOJE)).toMatchObject({ titulo: 'Relatório de fonoaudiologia', situacao: 'manual', dataDoDocumento: '2025-09-05', selos: ['registrado_a_mao'] })
  })

  it('linha: back de hoje sem ordem pelo documento e com conferir por tentativa; corrigido diz quem espera por você', () => {
    const aguardando: e.Registro = { ...REGISTRO_HOJE, status: 'aguardando', autor: null, tipo: 'documento' }
    const hoje = adaptarLinhaDoTempo([{ items: [aguardando, REGISTRO_HOJE], nextCursor: 'abc' }], MEDICA_HOJE)
    expect(hoje).toMatchObject({ temMais: true, ordenadaPeloDocumento: false, esperamPorVoce: [] })
    expect(hoje.registros[0]?.podeConferir).toBe(true)

    const corrigido = adaptarLinhaDoTempo([{ items: [REGISTRO_CORRIGIDO], nextCursor: null }], MEDICA_CORRIGIDO)
    expect(corrigido).toMatchObject({ temMais: false, ordenadaPeloDocumento: true })
    expect(corrigido.esperamPorVoce.map((r) => r.documentId)).toEqual([DOC])
  })

  it('documento: back de hoje com o que a matriz deixa; corrigido com o que o back diz', () => {
    const hoje: e.Documento = {
      documentId: DOC,
      status: 'lendo',
      recusa: null,
      totalDePaginas: 2,
      paginas: [
        { numero: 1, estado: 'pronta', confirmada: false },
        { numero: 2, estado: 'lendo', confirmada: false },
      ],
      cabecalho: { laboratorio: 'Laboratório Quelvara de Análises Clínicas', dataColeta: '2024-03-19', situacaoDataColeta: 'confirmar', dataLiberacao: '2024-03-20' },
      enviadoEm: '2026-11-27T14:32:00.000Z',
    }
    const daFamilia = adaptarDocumento(hoje, contextoVazio('responsavel'))
    expect(daFamilia).toMatchObject({ emAndamento: true, paginasLidas: 1, dataColeta: null, podeAbrir: true, podeBaixar: true, podeConferir: false, podeDescartar: false, origem: null })
    expect(daFamilia.doContrato).toBe(hoje)

    const corrigido = adaptarDocumento(
      { ...hoje, status: 'conferido', cabecalho: { ...hoje.cabecalho!, situacaoDataColeta: 'aceitar' }, podeAbrir: true, podeBaixar: false, podeConferir: false, origem: 'familia', enviadoPorVoce: false, podeConferirTambem: false, podeDescartar: false, conferencias: [{ userId: FAMILIA, origem: 'familia', em: '2026-11-27T14:40:00.000Z' }, { userId: MEDICA, origem: 'profissional', em: '2026-11-27T15:00:00.000Z' }] },
      MEDICA_CORRIGIDO,
    )
    expect(corrigido).toMatchObject({ emAndamento: false, dataColeta: '2024-03-19', podeAbrir: true, podeBaixar: false, semConferenciaDoMedico: false })
    expect(corrigido.conferidoPor.map((c) => [c.grupo, c.nome, c.ehVoce])).toEqual([
      ['familia', null, false],
      ['saude', 'Dra. Iolanda Ferraz Quintal', true],
    ])
  })
})

function leitura(campos: Partial<e.Leitura>): e.Leitura {
  return {
    readingId: LEITURA,
    ordem: 1,
    impresso: { exame: 'Contagem de plaquetas', valor: '353', unidade: 'x10³/µL', referencia: '150 - 450' },
    exameId: 'plaquetas',
    exameNome: 'Plaquetas',
    valor: 353,
    unidade: 'x10³/µL',
    valorPadrao: null,
    unidadePadrao: null,
    situacao: 'confirmar',
    motivos: ['fora_da_faixa_plausivel'],
    decisao: null,
    valorCorrigido: null,
    ...campos,
  }
}

function leituras(itens: e.Leitura[], dataColeta: e.Leituras['dataColeta'] = { valor: '2024-08-12', situacao: 'aceitar', motivos: [] }): e.Leituras {
  return { nomeConfere: true, dataColeta, paginas: [{ numero: 1, estado: 'pronta', confirmada: false, itens }] }
}

describe('conferência', () => {
  const aceito = leitura({
    readingId: '01926a00-0000-7000-8000-0000000000f2',
    ordem: 2,
    impresso: { exame: 'Hemoglobina', valor: '13,2', unidade: 'g/dL', referencia: null },
    exameId: 'hemoglobina',
    exameNome: 'Hemoglobina',
    valor: 13.2,
    unidade: 'g/dL',
    valorPadrao: 13.2,
    unidadePadrao: 'g/dL',
    situacao: 'aceitar',
    motivos: [],
  })

  it('back de hoje: item em dúvida sem unidade guardada; o campo não sabe a unidade e a correção não converte', () => {
    const c = adaptarConferencia(DOC, leituras([leitura({}), aceito]))
    const [plaquetas] = c.emDuvida
    expect(plaquetas).toMatchObject({ unidadeGuardada: null, unidadeDoCampo: null, fatorDoPapel: null, decisoesPossiveis: ['corrigido', 'nao_e_exame'], faltaDecidir: true })
    expect(valorParaGuardar(plaquetas!, 323)).toBeNull()
    expect(c.paginas[0]?.semDuvida.map((i) => [i.nome, i.fatorDoPapel, i.valorQueEntra])).toEqual([['Hemoglobina', 1, 13.2]])
    expect(c).toMatchObject({ faltamDecidir: 1, daVez: { pagina: 1, itemId: LEITURA }, leituraTerminada: true, totalDeValores: 2, valoresQueEntram: 1 })
    expect(faltaParaConfirmarOLaudo(c, null, '2026-11-28')).toEqual([{ tipo: 'decisoes', itens: [LEITURA] }])
  })

  it('back corrigido: digita como no papel e guarda na unidade de Exames (323 x10³/µL fica 323.000 /mm³)', () => {
    const c = adaptarConferencia(DOC, leituras([leitura({ unidadePadrao: '/mm³', fatorDoPapel: 1000, casasDecimais: 0 }), aceito]))
    const [plaquetas] = c.emDuvida
    expect(plaquetas).toMatchObject({ unidadeGuardada: '/mm³', unidadeDoCampo: 'x10³/µL', fatorDoPapel: 1000, casasDecimais: 0 })
    expect(valorParaGuardar(plaquetas!, 323)).toBe(323000)
    expect(valorParaGuardar({ fatorDoPapel: 1000, unidadeGuardada: '/mm³' }, 5.21)).toBe(5210)

    const decidido = adaptarConferencia(DOC, leituras([leitura({ unidadePadrao: '/mm³', fatorDoPapel: 1000, decisao: 'corrigido', valorCorrigido: 323000 }), aceito]))
    expect(decidido).toMatchObject({ faltamDecidir: 0, daVez: null, valoresQueEntram: 2, valoresSemGrafico: 0 })
    expect(faltaParaConfirmarOLaudo(decidido, null, '2026-11-28')).toEqual([])
  })

  it('data da coleta em dúvida e nome que não confere; GAMA GT sem exame fica sem gráfico', () => {
    const gamaGt = leitura({ exameId: null, exameNome: null, impresso: { exame: 'GAMA GT', valor: '12', unidade: 'UI/L', referencia: '5 a 25 UI/L' }, motivos: ['nome_nao_reconhecido'], decisao: 'nao_e_exame' })
    const c = adaptarConferencia(DOC, { ...leituras([gamaGt], { valor: null, situacao: 'confirmar', motivos: ['sem_data_de_coleta'] }), nomeConfere: false })
    expect(c.emDuvida[0]).toMatchObject({ nome: 'GAMA GT', nomeReconhecido: false, decisoesPossiveis: ['nao_e_exame'] })
    expect(c).toMatchObject({ nomeConfere: false, valoresSemGrafico: 1, valoresQueEntram: 0 })
    expect(c.dataDaColeta).toEqual({ lida: null, situacao: 'confirmar', motivos: ['sem_data_de_coleta'], precisaInformar: true })
    expect(faltaParaConfirmarOLaudo(c, '', '2026-11-28')).toEqual([{ tipo: 'data_da_coleta', problema: 'vazia' }])
    expect(faltaParaConfirmarOLaudo(c, '2099-01-01', '2026-11-28')).toEqual([{ tipo: 'data_da_coleta', problema: 'futura' }])
    expect(faltaParaConfirmarOLaudo(c, '2024-08-12', '2026-11-28')).toEqual([])
  })

  it('página ainda em leitura: o laudo não confirma', () => {
    const c = adaptarConferencia(DOC, { nomeConfere: true, dataColeta: null, paginas: [{ numero: 1, estado: 'lendo', confirmada: false, itens: [] }] })
    expect(faltaParaConfirmarOLaudo(c, null, '2026-11-28')).toEqual([{ tipo: 'leitura_em_andamento' }])
  })
})

describe('exames', () => {
  const exameHoje: e.Exame = { exameId: 'hemoglobina_glicada', nome: 'Hemoglobina glicada (HbA1c)', grupo: 'bioquimica', unidade: '%', ultimo: { valor: 5.4, dataColeta: '2024-08-12' } }

  it('lista: back de hoje sem pontos (o gráfico abre a um clique); corrigido com os pontos; sempre em ordem alfabética', () => {
    const hoje = adaptarExames({ items: [exameHoje, { ...exameHoje, exameId: 'colesterol_total', nome: 'Colesterol total' }] })
    expect(hoje.map((x) => [x.nome, x.pontos, x.coletas])).toEqual([
      ['Colesterol total', null, null],
      ['Hemoglobina glicada (HbA1c)', null, null],
    ])
    const corrigido = adaptarExames({
      items: [{ ...exameHoje, coletas: 2, casasDecimais: 1, pontos: [{ dataColeta: '2023-04-11', valor: 5.2 }, { dataColeta: '2024-08-12', valor: 5.4 }] }],
    })
    expect(corrigido[0]).toMatchObject({ coletas: 2, casasDecimais: 1, pontos: [{ dataColeta: '2023-04-11', valor: 5.2 }, { dataColeta: '2024-08-12', valor: 5.4 }] })
  })

  it('série: back de hoje decide pela matriz; corrigido diz por ponto quem enviou e o que quem olha pode fazer', () => {
    const ponto: e.Ponto = { dataColeta: '2023-10-17', valor: 5, laboratorio: 'Laboratório Quelvara de Análises Clínicas', referencia: '4,0 a 5,6 %', documentId: DOC }
    const serieHoje: e.Serie = { exameId: 'hemoglobina_glicada', nome: 'Hemoglobina glicada (HbA1c)', unidade: '%', casasDecimais: 1, pontos: [ponto, { ...ponto, referencia: '4,0 - 5,6' }] }
    expect(adaptarSerie(serieHoje, MEDICA_HOJE).pontos[0]).toMatchObject({ podeVerLaudo: true, podeBaixar: false, origem: null, semConferenciaDoMedico: null })
    // Só os próprios (o essencial) e sem saber quem enviou: tenta; a escola, nunca.
    expect(adaptarSerie(serieHoje, contextoVazio('profissional_essencial')).pontos[0]?.podeVerLaudo).toBe(true)
    expect(adaptarSerie(serieHoje, contextoVazio('escola')).pontos[0]?.podeVerLaudo).toBe(false)
    expect(adaptarSerie(serieHoje, contextoVazio('responsavel')).pontos[0]).toMatchObject({ podeVerLaudo: true, podeBaixar: true })
    expect(adaptarSerie(serieHoje, MEDICA_HOJE).referencias).toEqual(['4,0 a 5,6 %', '4,0 - 5,6'])

    const corrigida = adaptarSerie(
      { ...serieHoje, pontos: [{ ...ponto, origem: 'familia', enviadoPor: FAMILIA, podeAbrir: true, podeBaixar: false, conferencias: [{ userId: FAMILIA, origem: 'familia', em: '2023-10-19T12:10:00.000Z' }] }] },
      MEDICA_CORRIGIDO,
    )
    expect(corrigida.pontos[0]).toMatchObject({ podeVerLaudo: true, podeBaixar: false, origem: 'familia', semConferenciaDoMedico: true })
    expect(corrigida.pontos[0]?.enviadoPor).toMatchObject({ id: FAMILIA, grupo: 'familia', ehVoce: false })
  })
})

describe('sobre, escola, avisos e observações', () => {
  it('o cartão: "Título: texto" separado, linha sem título como está, título sem texto some, crise marcada', () => {
    expect(separarLinhas('Comunicação: frases curtas.\n\nGosta de música.\nRestrição alimentar:\nNuma crise: falar baixo.')).toEqual([
      { titulo: 'Comunicação', texto: 'frases curtas.', ehCrise: false },
      { titulo: null, texto: 'Gosta de música.', ehCrise: false },
      { titulo: 'Numa crise', texto: 'falar baixo.', ehCrise: true },
    ])
    expect(adaptarSobre({ conteudo: null })).toEqual({ texto: null, linhas: [], escritoEm: null, versaoId: null })
  })

  it('visão da escola: back de hoje sem a hora do ciente; corrigido com ela', () => {
    const hoje: e.VisaoDaEscola = {
      sobre: { conteudo: 'Numa crise: falar baixo.', criadoEm: '2026-10-05T13:00:00.000Z' },
      alertas: [
        { alertId: DOC, texto: 'Dormiu pouco.', origem: 'familia', criadoEm: '2026-11-27T10:30:00.000Z', lido: false },
        { alertId: LEITURA, texto: 'Retorno em dezembro.', origem: 'profissional', criadoEm: '2026-11-18T14:30:00.000Z', lido: true },
      ],
      observacoes: [{ observacaoId: LEITURA, tema: 'rotina', texto: 'Participou bem.', autor: ESCOLA, criadoEm: '2026-11-10T16:00:00.000Z' }],
    }
    const deHoje = adaptarVisaoDaEscola(hoje, contextoVazio('escola'))
    expect(deHoje.avisos.map((a) => [a.origem, a.podeMarcarCiente, a.cienteEm])).toEqual([
      ['familia', true, null],
      ['profissional', false, null],
    ])
    expect(deHoje.sobre.linhas[0]?.ehCrise).toBe(true)
    expect(deHoje.observacoes[0]).toMatchObject({ daMinhaConta: true, autorNome: null })

    const escolaCorrigido: ContextoDoAdaptador = { eu: { id: ESCOLA, nome: 'Escola Girassol de Exemplo', tipoDeConta: 'escola', verificado: false }, perfil: 'escola', pessoas: [] }
    const corrigido = adaptarVisaoDaEscola(
      { ...hoje, alertas: hoje.alertas.map((a) => ({ ...a, cienteEm: a.lido ? '2026-11-19T11:20:00.000Z' : null })) },
      escolaCorrigido,
    )
    expect(corrigido.avisos[1]?.cienteEm).toBe('2026-11-19T11:20:00.000Z')
    expect(corrigido.observacoes[0]).toMatchObject({ daMinhaConta: true, autorNome: 'Escola Girassol de Exemplo' })
    expect(adaptarObservacoes(hoje, contextoVazio('responsavel'))[0]?.daMinhaConta).toBe(false)
  })

  it('avisos: back de hoje acha a linha de ciente de quem não é família; corrigido pelo id de quem usa', () => {
    const alertas: e.Alertas = {
      items: [
        {
          alertId: DOC,
          texto: 'Retorno em 30 dias.',
          origem: 'profissional',
          autor: MEDICA,
          verificado: true,
          criadoEm: '2026-11-27T02:31:47.701037+00:00',
          encerradoEm: null,
          lido: true,
          destinatarios: [{ userId: ESCOLA, cienteEm: '2026-11-27T02:31:53.834384+00:00' }],
        },
      ],
    }
    expect(adaptarAvisos(alertas, contextoVazio('escola'))[0]).toMatchObject({ cienteEm: '2026-11-27T02:31:53.834384+00:00', podeMarcarCiente: false })
    const daMedica = adaptarAvisos(alertas, MEDICA_CORRIGIDO)[0]
    expect(daMedica?.autor).toMatchObject({ id: MEDICA, ehVoce: true, nome: 'Dra. Iolanda Ferraz Quintal', grupo: 'saude' })
    expect(daMedica?.cienteEm).toBeNull()
  })
})
