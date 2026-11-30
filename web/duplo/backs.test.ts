// Os três backs que o duplo imita (29/11/2026): o corrigido (lacunas), o da dev (d4f1cdb) e o da demonstração
// (origin/arthur-correcoes-back). Aqui fica o que muda de um para outro nas rotas que o front usa; a forma de cada
// resposta, modo a modo, está em rotas.test.ts.
import * as v from 'valibot'
import { describe, expect, it } from 'vitest'
import * as e from '../contrato/esquemas.ts'
import { CRIANCA, PESSOAS, TEMPOS } from './cenarios.ts'
import type { BackVivo } from './contexto.ts'
import { IDS_DO_ESTADO_BASE } from './estado-inicial.ts'
import { Cliente, entrar, enviarLaudo, novoDuplo, tokenDoLink, ultimoAvisoPara } from './teste-apoio.ts'

const filho = CRIANCA.childId
const HORA = 60 * 60_000

function modo(back: BackVivo | 'corrigido') {
  return back === 'corrigido' ? novoDuplo() : novoDuplo({ lacunas: false, back })
}

/** Entra pelo aparelho confiável da família, com `dispositivoCompartilhado` no corpo, e devolve o Set-Cookie. */
function entrarCompartilhado(back: BackVivo | 'corrigido', compartilhado: unknown): { status: number; cookie: unknown } {
  const { nucleo } = modo(back)
  const navegador = new Cliente(nucleo)
  navegador.post('/auth/link', { email: PESSOAS.familia.email, celular: PESSOAS.familia.celular })
  const token = tokenDoLink(ultimoAvisoPara(nucleo, PESSOAS.familia.email))
  const resposta = navegador.post('/auth/link/confirm', {
    token,
    deviceId: PESSOAS.familia.aparelhoConfiavel,
    dispositivoCompartilhado: compartilhado,
  })
  return { status: resposta.status, cookie: resposta.cabecalhos['set-cookie'] }
}

function venceEm(cookie: unknown): number {
  const data = /expires=([^;]+)/.exec(String(cookie))?.[1]
  return data === undefined ? Number.NaN : Date.parse(data)
}

describe('entrada em computador compartilhado (desde d4f1cdb)', () => {
  it('a sessão dura 4 horas no back da dev; o da demonstração ignora o campo (30 dias)', () => {
    const quatroHoras = entrarCompartilhado('dev', true)
    const trintaDias = entrarCompartilhado('dev', false)
    expect([quatroHoras.status, trintaDias.status]).toEqual([204, 204])
    expect(venceEm(trintaDias.cookie) - venceEm(quatroHoras.cookie)).toBe(30 * 24 * HORA - 4 * HORA)
    expect(venceEm(entrarCompartilhado('demonstracao', true).cookie)).toBe(venceEm(trintaDias.cookie))
    // bool? do System.Text.Json: texto não passa, nem no modo que ignora o campo.
    expect(entrarCompartilhado('dev', 'true').status).toBe(400)
  })
})

describe('rotas que só o back da dev tem', () => {
  it('quem sou eu, descartar e várias séries dão 404 do roteamento no back da demonstração', () => {
    const familia = entrar(modo('demonstracao').nucleo, 'familia')
    for (const resposta of [
      familia.get('/me'),
      familia.post(`/documents/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}/discard`),
      familia.get(`/children/${filho}/exams/series`),
    ]) {
      expect([resposta.status, resposta.json().title]).toEqual([404, 'Not Found'])
    }
  })

  it('várias séries numa leitura: só exames com ponto, em ordem de código; codes vazio ou longo é 400', () => {
    const familia = entrar(modo('dev').nucleo, 'familia')
    const todas = v.parse(e.Series, familia.get(`/children/${filho}/exams/series`).json()).series
    const codigos = todas.map((s) => s.exameId)
    expect(codigos).toEqual([...codigos].sort())
    expect(todas.every((s) => s.pontos.length > 0 && s.pontos.every((p) => p.enviadoPor !== undefined))).toBe(true)
    const duas = v.parse(e.Series, familia.get(`/children/${filho}/exams/series?codes=hemoglobina_glicada,glicose_jejum,nao_existe`).json())
    expect(duas.series.map((s) => s.exameId)).toEqual(['glicose_jejum', 'hemoglobina_glicada'])
    expect(duas.series[1]).toMatchObject({ unidade: '%', casasDecimais: 1 })
    for (const consulta of ['codes=', 'codes=,,', `codes=${'x'.repeat(65)}`]) {
      expect(familia.get(`/children/${filho}/exams/series?${consulta}`).json().type).toBe('https://sanduleak.local/erros/dados_invalidos')
    }
    // A série de um exame sem ponto responde a unidade padrão do catálogo: é ela que a decisão "corrigido" exige.
    expect(familia.get(`/children/${filho}/exams/ferritina/series`).json()).toMatchObject({ exameId: 'ferritina', unidade: 'ng/mL', pontos: [] })
  })
})

describe('leituras de quem confirma sem ver as curvas (6ca5f58, back da demonstração)', () => {
  it('o essencial lê as leituras do que enviou no back da demonstração; no da dev, 404', () => {
    for (const back of ['demonstracao', 'dev'] as const) {
      const duplo = modo(back)
      const taissa = entrar(duplo.nucleo, 'profissional')
      const id = enviarLaudo(taissa, filho, 'barrado')
      duplo.avancar(TEMPOS.pronta)
      const leituras = taissa.get(`/documents/${id}/readings`)
      expect(leituras.status, back).toBe(back === 'demonstracao' ? 200 : 404)
      // O laudo da família continua fora do alcance dela nos dois.
      expect(taissa.get(`/documents/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}/readings`).status, back).toBe(404)
    }
  })
})

describe('o documento descartado (desde d4f1cdb)', () => {
  it('404 na decisão e na confirmação; 409 no registro à mão, como o back', () => {
    const duplo = modo('dev')
    const familia = entrar(duplo.nucleo, 'familia')
    const lido = enviarLaudo(familia, filho, 'barrado')
    const semLeitura = enviarLaudo(familia, filho, 'sem-leitura')
    duplo.avancar(TEMPOS.pronta)
    const item = v.parse(e.Leituras, familia.get(`/documents/${lido}/readings`).json()).paginas[0]?.itens[0]
    expect(familia.post(`/documents/${lido}/discard`).status).toBe(204)
    expect(familia.post(`/documents/${semLeitura}/discard`).status).toBe(204)
    expect(familia.post(`/readings/${item?.readingId}/decision`, { decisao: 'nao_e_exame' }).status).toBe(404)
    expect(familia.post(`/documents/${lido}/pages/1/confirm`, {}).status).toBe(404)
    expect(familia.post(`/documents/${semLeitura}/manual`, { data: '2024-05-02', tipo: 'Receita' }).json().type).toBe(
      'https://sanduleak.local/erros/documento_com_leitura',
    )
  })
})
