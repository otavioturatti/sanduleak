// Decisão do Arthur de 28/11/2026: a médica nível tudo pode mudar um valor do laudo que a família já conferiu, antes
// de "Conferir também", e o valor mudado fica com o nome dela. LACUNA: o back da dev responde 404 (ela não pode
// decidir) ou 409 (a página já foi confirmada). Como toda correção, leva a unidade padrão do exame.
import * as v from 'valibot'
import { describe, expect, it } from 'vitest'
import * as e from '../contrato/esquemas.ts'
import { CRIANCA, PESSOAS } from './cenarios.ts'
import { IDS_DO_ESTADO_BASE } from './estado-inicial.ts'
import { entrar, novoDuplo, type Cliente } from './teste-apoio.ts'

const filho = CRIANCA.childId
const outubro = IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro

function itens(cliente: Cliente, documentId: string): e.Leitura[] {
  return v.parse(e.Leituras, cliente.get(`/documents/${documentId}/readings`).json()).paginas.flatMap((p) => p.itens)
}

function glicadaDe(cliente: Cliente): e.Leitura {
  const item = itens(cliente, outubro).find((i) => i.exameId === 'hemoglobina_glicada')
  if (!item) throw new Error('hemoglobina glicada ausente')
  return item
}

function pontosDaGlicada(cliente: Cliente): [string, number | null][] {
  return v
    .parse(e.Serie, cliente.get(`/children/${filho}/exams/hemoglobina_glicada/series`).json())
    .pontos.map((p) => [p.dataColeta, p.valor])
}

describe('a médica muda um valor que a família conferiu (LACUNA)', () => {
  it('antes de "Conferir também": o valor novo entra na curva no lugar do antigo, com o nome dela', () => {
    const duplo = novoDuplo()
    const medica = entrar(duplo.nucleo, 'medica')
    const glicada = glicadaDe(medica)
    expect(glicada).toMatchObject({ decisao: null, decididaPor: null })
    expect(pontosDaGlicada(medica)).toContainEqual(['2023-10-17', 5])

    expect(medica.post(`/readings/${glicada.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 5.2, unidadeCorrigida: '%' }).status).toBe(204)
    expect(glicadaDe(medica)).toMatchObject({ decisao: 'corrigido', valorCorrigido: 5.2, decididaPor: PESSOAS.medica.userId })
    const pontos = pontosDaGlicada(medica)
    expect(pontos.filter(([dia]) => dia === '2023-10-17')).toEqual([['2023-10-17', 5.2]])
    // A família vê o mesmo valor: é o mesmo laudo.
    expect(pontosDaGlicada(entrar(duplo.nucleo, 'familia')).filter(([dia]) => dia === '2023-10-17')).toEqual([['2023-10-17', 5.2]])

    // Ela confere também, e depois disso não muda mais.
    expect(medica.post(`/documents/${outubro}/validate`).status).toBe(204)
    expect(medica.post(`/readings/${glicada.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 5.3 }).status).toBe(409)
  })

  it('só o valor de exame reconhecido, só "corrigido", e só a médica nível tudo', () => {
    const duplo = novoDuplo()
    const medica = entrar(duplo.nucleo, 'medica')
    const glicada = glicadaDe(medica)
    expect(medica.post(`/readings/${glicada.readingId}/decision`, { decisao: 'nao_e_exame' }).json().type).toBe(
      'https://sanduleak.local/erros/decisao_invalida',
    )
    expect(medica.post(`/readings/${glicada.readingId}/decision`, { decisao: 'corrigido' }).status).toBe(400)
    // Nível essencial não vê o laudo da família: 404.
    expect(entrar(duplo.nucleo, 'profissional').post(`/readings/${glicada.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 1 }).status).toBe(404)
    // A família, depois de confirmar, não muda mais.
    expect(entrar(duplo.nucleo, 'familia').post(`/readings/${glicada.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 1 }).status).toBe(409)
  })

  it('com o back de hoje (sem as lacunas), a médica continua sem poder decidir', () => {
    const duplo = novoDuplo({ lacunas: false })
    const medica = entrar(duplo.nucleo, 'medica')
    const glicada = itens(medica, outubro).find((i) => i.exameId === 'hemoglobina_glicada')
    expect(glicada?.decididaPor).toBeUndefined()
    expect(medica.post(`/readings/${glicada?.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 5.2 }).status).toBe(404)
  })
})
