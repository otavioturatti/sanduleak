// O cenário "barrado" com o back de hoje (lacunas desligadas), de ponta a ponta: enviar o laudo 01, acompanhar
// avançando o relógio, ler, tentar confirmar antes de decidir (409), ver que "certo" não vale (400), corrigir 51 para
// 5,1, confirmar a página, e achar o valor na curva e o registro na linha do tempo. A cena do back corrigido, com
// duas páginas e uma confirmação por laudo, está em lacunas.test.ts.
import * as v from 'valibot'
import { describe, expect, it } from 'vitest'
import { chavesDesconhecidas } from '../contrato/estrito.ts'
import * as e from '../contrato/esquemas.ts'
import { CRIANCA, TEMPOS } from './cenarios.ts'
import { entrar, novoDuplo, pdfFicticio, type Cliente } from './teste-apoio.ts'

function validar<T extends v.GenericSchema>(esquema: T, bruto: unknown): v.InferOutput<T> {
  const resultado = v.safeParse(esquema, bruto)
  expect(resultado.success, JSON.stringify(resultado.issues?.slice(0, 2))).toBe(true)
  if (!resultado.success) throw new Error('fora do contrato')
  expect(chavesDesconhecidas(bruto, resultado.output)).toEqual([])
  return resultado.output
}

function statusDo(familia: Cliente, documentId: string): string {
  return validar(e.Documento, familia.get(`/documents/${documentId}`).json()).status
}

describe('cena barrado', () => {
  it('vai do envio ao valor corrigido na curva e ao registro na linha do tempo', () => {
    const duplo = novoDuplo({ lacunas: false })
    const familia = entrar(duplo.nucleo, 'familia')
    const filho = CRIANCA.childId

    expect(familia.post('/__duplo/proximo-envio', { cenario: 'barrado' }).status).toBe(204)
    const envio = familia.post(`/children/${filho}/documents`, pdfFicticio(), { cabecalhos: { 'content-type': 'application/pdf' } })
    expect(envio.status).toBe(202)
    expect(envio.cabecalhos['location']).toMatch(/^\/api\/v1\/documents\//)
    const { documentId } = validar(e.DocumentoEnviado, envio.json())

    // Acompanhar: o estado é função do relógio, calculado a cada consulta.
    expect(statusDo(familia, documentId)).toBe('recebido')
    expect(familia.get(`/documents/${documentId}/pages/1`).status).toBe(404)
    duplo.avancar(TEMPOS.limpando)
    expect(statusDo(familia, documentId)).toBe('limpando')
    duplo.avancar(TEMPOS.aguardandoLeitura - TEMPOS.limpando)
    expect(statusDo(familia, documentId)).toBe('aguardando_leitura')
    const imagem = familia.get(`/documents/${documentId}/pages/1`)
    expect(imagem.status).toBe(200)
    expect(imagem.cabecalhos['content-type']).toBe('image/png')
    expect(imagem.cabecalhos['cache-control']).toBe('no-store')
    expect([...imagem.bytes.subarray(0, 4)]).toEqual([0x89, 0x50, 0x4e, 0x47])
    duplo.avancar(TEMPOS.lendo - TEMPOS.aguardandoLeitura)
    expect(statusDo(familia, documentId)).toBe('lendo')
    duplo.avancar(TEMPOS.pronta - TEMPOS.lendo)
    const pronto = validar(e.Documento, familia.get(`/documents/${documentId}`).json())
    expect(pronto.status).toBe('aguardando_conferencia')
    expect(pronto.paginas).toEqual([{ numero: 1, estado: 'pronta', confirmada: false }])
    expect(pronto.cabecalho?.dataColeta).toBe('2024-03-19')

    // Ler: um item em "confirmar", sem valor padrão (como no acervo real).
    const leituras = validar(e.Leituras, familia.get(`/documents/${documentId}/readings`).json())
    expect(leituras.nomeConfere).toBe(true)
    expect(leituras.dataColeta).toEqual({ valor: '2024-03-19', situacao: 'aceitar', motivos: [] })
    const itens = leituras.paginas[0]?.itens ?? []
    expect(itens).toHaveLength(17)
    const emDuvida = itens.filter((i) => i.situacao === 'confirmar')
    expect(emDuvida).toHaveLength(1)
    const glicada = emDuvida[0]
    if (!glicada) throw new Error('item em dúvida ausente')
    expect(glicada).toMatchObject({
      exameId: 'hemoglobina_glicada',
      exameNome: 'Hemoglobina glicada (HbA1c)',
      valor: 51,
      valorPadrao: null,
      unidadePadrao: null,
      motivos: ['fora_da_faixa_plausivel'],
      decisao: null,
    })
    expect(glicada.impresso.referencia).toBe('4,0 a 5,6 %')

    // Confirmar antes de decidir: 409.
    const cedo = familia.post(`/documents/${documentId}/pages/1/confirm`, {})
    expect(cedo.status).toBe(409)
    expect(cedo.json().type).toBe('https://sanduleak.local/erros/decisoes_pendentes')

    // "certo" não vale para item sem valor padrão; a pessoa olha a imagem e corrige.
    const certo = familia.post(`/readings/${glicada.readingId}/decision`, { decisao: 'certo' })
    expect(certo.status).toBe(400)
    expect(certo.json().type).toBe('https://sanduleak.local/erros/decisao_invalida')
    // Desde d4f1cdb o back exige a unidade em que o valor foi digitado, a padrão do exame, que o item barrado não traz.
    const semUnidade = familia.post(`/readings/${glicada.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 5.1 })
    expect([semUnidade.status, semUnidade.json().title]).toEqual([400, 'Informe a unidade em que está digitando o valor corrigido.'])
    const corrigido = familia.post(`/readings/${glicada.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 5.1, unidadeCorrigida: '%' })
    expect(corrigido.status).toBe(204)
    const depois = validar(e.Leituras, familia.get(`/documents/${documentId}/readings`).json())
    expect(depois.paginas[0]?.itens.find((i) => i.readingId === glicada.readingId)).toMatchObject({
      decisao: 'corrigido',
      valorCorrigido: 5.1,
    })

    // Confirmar: um resultado por item com exame.
    const confirmacao = familia.post(`/documents/${documentId}/pages/1/confirm`, {})
    expect(confirmacao.status).toBe(201)
    expect(validar(e.PaginaConfirmada, confirmacao.json())).toEqual({ resultados: 17 })
    expect(statusDo(familia, documentId)).toBe('conferido')
    expect(familia.post(`/documents/${documentId}/pages/1/confirm`, {}).status).toBe(409)

    // O valor corrigido entra na curva, entre os pontos antigos, pela data da coleta.
    const serie = validar(e.Serie, familia.get(`/children/${filho}/exams/hemoglobina_glicada/series`).json())
    expect(serie).toMatchObject({ exameId: 'hemoglobina_glicada', unidade: '%', casasDecimais: 1 })
    expect(serie.pontos.map((p) => [p.dataColeta, p.valor])).toEqual([
      ['2023-04-11', 5.2],
      ['2023-10-17', 5],
      ['2024-03-19', 5.1],
      ['2024-08-12', 5.4],
    ])
    expect(serie.pontos[2]).toMatchObject({
      laboratorio: 'Laboratório Quelvara de Análises Clínicas',
      referencia: '4,0 a 5,6 %',
      documentId,
    })
    const exames = validar(e.Exames, familia.get(`/children/${filho}/exams`).json())
    expect(exames.items.find((x) => x.exameId === 'hemoglobina_glicada')?.ultimo).toEqual({ valor: 5.4, dataColeta: '2024-08-12' })

    // O registro entra na linha do tempo, no topo (o back de hoje ordena pela entrada), como "exame" conferido.
    const linha = validar(e.LinhaDoTempo, familia.get(`/children/${filho}/timeline`).json())
    expect(linha.items[0]).toMatchObject({ tipo: 'exame', status: 'conferido', documentId, verificado: false })
    expect(linha.items.filter((r) => r.documentId === documentId)).toHaveLength(1)
  })
})
