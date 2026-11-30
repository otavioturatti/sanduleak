// O contrato contra os três backs vivos de 29/11/2026: o da dev (d4f1cdb), o da demonstração
// (origin/arthur-correcoes-back) e o corrigido (servidor falso com as lacunas). Nada que só um deles manda pode ser
// obrigatório no esquema, e o que o back da dev pode mandar nulo tem de passar. As respostas abaixo seguem a forma
// de contrato/exemplos (sem ler arquivo: esta pasta também é conferida pelo tsconfig do navegador, sem os tipos do node).
import * as v from 'valibot'
import { describe, expect, it } from 'vitest'
import { STATUS_DO_DOCUMENTO, STATUS_QUE_NAO_CHEGA } from './codigos.ts'
import * as e from './esquemas.ts'
import { MATRIZ, permissao } from './matriz.ts'
import { ROTAS } from './rotas.ts'

const DOC = '01a21ad7-975a-76c9-ac80-b941b4c11f42'
const QUEM = '01a21ad6-2274-7b23-87f2-51e0a3d940f3'

/** Tira de um objeto as chaves pedidas (para montar a resposta do back que não tem os campos). */
function sem(objeto: Record<string, unknown>, chaves: readonly string[]): Record<string, unknown> {
  return Object.fromEntries(Object.entries(objeto).filter(([chave]) => !chaves.includes(chave)))
}

const DOCUMENTO_DA_DEV = {
  documentId: DOC,
  status: 'aguardando_conferencia',
  recusa: null,
  totalDePaginas: 1,
  paginas: [{ numero: 1, estado: 'pronta', confirmada: false }],
  cabecalho: { laboratorio: 'Laboratório Quelvara de Análises Clínicas', dataColeta: '2024-03-06', situacaoDataColeta: 'aceitar', dataLiberacao: null },
  enviadoEm: '2026-11-27T02:31:06.33029+00:00',
  origem: 'familia',
  podeConferir: true,
  podeAbrir: true,
  podeBaixar: true,
  podeDescartar: true,
  enviadoPorVoce: true,
}

const REGISTRO_DA_DEV = {
  tipo: 'exame',
  status: 'conferido',
  data: '2026-11-27T02:31:28.982695+00:00',
  autor: QUEM,
  verificado: false,
  documentId: DOC,
  dataInformada: null,
  tipoInformado: null,
  origem: 'familia',
  laboratorio: 'Laboratório Quelvara de Análises Clínicas',
  dataColeta: '2024-03-06',
  podeConferir: true,
  recusa: null,
}

const SERIE_DA_DEV = {
  exameId: 'colesterol_hdl',
  nome: 'Colesterol HDL',
  unidade: 'mg/dL',
  casasDecimais: 0,
  pontos: [{ dataColeta: '2024-03-06', valor: 56, laboratorio: null, referencia: 'Maior que 45 mg/dL', documentId: DOC, enviadoPor: QUEM }],
}

describe('o contrato aceita os três backs', () => {
  it('documento: com as bandeiras de d4f1cdb e sem elas (back da demonstração)', () => {
    expect(v.safeParse(e.Documento, DOCUMENTO_DA_DEV).success).toBe(true)
    const daDemonstracao = sem(DOCUMENTO_DA_DEV, ['origem', 'podeConferir', 'podeAbrir', 'podeBaixar', 'podeDescartar', 'enviadoPorVoce'])
    expect(v.safeParse(e.Documento, daDemonstracao).success).toBe(true)
  })

  it('registro: origem nula (o back declara string?), recusado, e a forma sem os campos de d4f1cdb', () => {
    expect(v.safeParse(e.Registro, REGISTRO_DA_DEV).success).toBe(true)
    expect(v.safeParse(e.Registro, { ...REGISTRO_DA_DEV, origem: null }).success).toBe(true)
    expect(v.safeParse(e.Registro, sem(REGISTRO_DA_DEV, ['origem', 'laboratorio', 'dataColeta', 'podeConferir', 'recusa'])).success).toBe(true)
    expect(v.safeParse(e.Registro, { ...REGISTRO_DA_DEV, status: 'recusado', recusa: 'senha_de_abertura' }).success).toBe(true)
  })

  it('exame, série e criança: com e sem os campos de d4f1cdb', () => {
    const exame = { exameId: 'colesterol_hdl', nome: 'Colesterol HDL', grupo: 'bioquimica', unidade: 'mg/dL', ultimo: { valor: 56, dataColeta: '2024-03-06' } }
    expect(v.safeParse(e.Exame, exame).success).toBe(true)
    expect(v.safeParse(e.Exame, { ...exame, coletas: 1, casasDecimais: 0, pontos: [{ dataColeta: '2024-03-06', valor: 56 }] }).success).toBe(true)
    expect(v.safeParse(e.Serie, SERIE_DA_DEV).success).toBe(true)
    const semQuemEnviou = { ...SERIE_DA_DEV, pontos: SERIE_DA_DEV.pontos.map((p) => sem(p, ['enviadoPor'])) }
    expect(v.safeParse(e.Serie, semQuemEnviou).success).toBe(true)
    expect(v.safeParse(e.Series, { series: [SERIE_DA_DEV] }).success).toBe(true)
    const crianca = { childId: QUEM, nome: 'Criança Fictícia', perfil: null, nivel: null, vinculo: 'pendente' }
    expect(v.safeParse(e.Crianca, crianca).success).toBe(true)
    expect(v.safeParse(e.Crianca, { ...crianca, dataNascimento: '2020-03-14' }).success).toBe(true)
  })

  it('ponto sem valor não derruba a série inteira (o adaptador o deixa fora do gráfico)', () => {
    const comBuraco = { ...SERIE_DA_DEV, pontos: [...SERIE_DA_DEV.pontos, { ...SERIE_DA_DEV.pontos[0], dataColeta: '2024-08-12', valor: null }] }
    expect(v.safeParse(e.Serie, comBuraco).success).toBe(true)
  })
})

describe('o que d4f1cdb trouxe', () => {
  it('"descartado" existe no back e nunca chega ao front: fica fora do que as respostas trazem', () => {
    expect(STATUS_QUE_NAO_CHEGA).toEqual(['descartado'])
    for (const estado of STATUS_QUE_NAO_CHEGA) expect((STATUS_DO_DOCUMENTO as readonly string[]).includes(estado)).toBe(false)
    expect(v.safeParse(e.Documento, { ...DOCUMENTO_DA_DEV, status: 'descartado' }).success).toBe(false)
  })

  it('descartar: a família, qualquer documento; os outros, o que enviaram; a escola, nada', () => {
    expect(MATRIZ.DescartarDocumento).toEqual(['sim', 'so_proprios', 'so_proprios', 'nao', 'so_proprios', 'so_proprios'])
    expect(permissao('responsavel', 'DescartarDocumento')).toBe('sim')
    expect(ROTAS.descartarLaudo.erros).toEqual(['pagina_ja_confirmada'])
  })

  it('as rotas que nasceram em d4f1cdb não são mais lacuna, e o back da demonstração não as tem', () => {
    for (const nome of ['eu', 'descartarLaudo', 'series'] as const) {
      expect('lacuna' in ROTAS[nome], nome).toBe(false)
      expect('soNaDev' in ROTAS[nome], nome).toBe(true)
    }
    for (const nome of ['pessoas', 'confirmarLaudo'] as const) expect('lacuna' in ROTAS[nome], nome).toBe(true)
  })
})
