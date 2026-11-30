// Erros de decisão e de confirmação (Exams/Decidir/DecidirLeitura.cs e Exams/ConfirmarPagina/ConfirmarPagina.cs),
// na ordem de checagem do back. Rodam com as lacunas desligadas, como o back da dev (d4f1cdb): a unidade padrão nula
// no item em dúvida, a unidade obrigatória em "corrigido", a confirmação página a página.
import { describe, expect, it } from 'vitest'
import { exameDoCatalogo } from './catalogo.ts'
import type { BackVivo } from './contexto.ts'
import { CRIANCA, TEMPOS } from './cenarios.ts'
import { entrar, enviarLaudo, novoDuplo, semTraceId, type Cliente } from './teste-apoio.ts'

interface Item {
  readingId: string
  exameId: string | null
  situacao: string
  motivos: string[]
  valorPadrao: number | null
  unidadePadrao: string | null
  decisao: string | null
}

function prepararLaudo(cenario: string, avancarAte: number = TEMPOS.pronta, back: BackVivo = 'dev') {
  const duplo = novoDuplo({ lacunas: false, back })
  const familia = entrar(duplo.nucleo, 'familia')
  const documentId = enviarLaudo(familia, CRIANCA.childId, cenario)
  duplo.avancar(avancarAte)
  const itens = (): Item[] => familia.get(`/documents/${documentId}/readings`).json().paginas.flatMap((p: { itens: Item[] }) => p.itens)
  return { duplo, familia, documentId, itens }
}

function erro(cliente: Cliente, caminho: string, corpo: unknown): [number, string] {
  const resposta = cliente.post(caminho, corpo)
  return [resposta.status, String(resposta.json().type ?? resposta.json().title)]
}

const DECISAO_INVALIDA = 'https://sanduleak.local/erros/decisao_invalida'

describe('decisão', () => {
  it('"certo" exige valor padrão; "corrigido" exige valor; decisão fora da lista é 400', () => {
    const { familia, itens } = prepararLaudo('barrado')
    const glicada = itens().find((i) => i.situacao === 'confirmar')
    if (!glicada) throw new Error('item em dúvida ausente')
    const caminho = `/readings/${glicada.readingId}/decision`
    expect(erro(familia, caminho, { decisao: 'certo' })).toEqual([400, DECISAO_INVALIDA])
    const semValor = familia.post(caminho, { decisao: 'corrigido' })
    expect(semTraceId(semValor)).toEqual({ type: DECISAO_INVALIDA, title: 'Informe o valor corrigido.', status: 400 })
    expect(erro(familia, caminho, { decisao: 'talvez' })).toEqual([400, DECISAO_INVALIDA])
    expect(erro(familia, caminho, {})).toEqual([400, DECISAO_INVALIDA])
    // Número em texto vale (opções Web do System.Text.Json); vale a última decisão.
    expect(familia.post(caminho, { decisao: 'nao_e_exame' }).status).toBe(204)
    expect(familia.post(caminho, { decisao: 'corrigido', valorCorrigido: '5.1', unidadeCorrigida: '%' }).status).toBe(204)
    expect(itens().find((i) => i.readingId === glicada.readingId)?.decisao).toBe('corrigido')
    // Item aceito também pode ser decidido ("certo" vale porque tem valor padrão).
    const aceito = itens().find((i) => i.situacao === 'aceitar')
    expect(familia.post(`/readings/${aceito?.readingId}/decision`, { decisao: 'certo' }).status).toBe(204)
  })

  it('"corrigido" exige a unidade padrão do exame, sem diferença de maiúsculas, e não converte (d4f1cdb)', () => {
    const { familia, itens } = prepararLaudo('barrado')
    const glicada = itens().find((i) => i.situacao === 'confirmar')
    const caminho = `/readings/${glicada?.readingId}/decision`
    const titulo = (corpo: unknown) => {
      const resposta = familia.post(caminho, corpo)
      return [resposta.status, resposta.status === 204 ? null : resposta.json().title]
    }
    expect(titulo({ decisao: 'corrigido', valorCorrigido: 5.1 })).toEqual([400, 'Informe a unidade em que está digitando o valor corrigido.'])
    expect(titulo({ decisao: 'corrigido', valorCorrigido: 5.1, unidadeCorrigida: '  ' })).toEqual([400, 'Informe a unidade em que está digitando o valor corrigido.'])
    expect(titulo({ decisao: 'corrigido', valorCorrigido: 51, unidadeCorrigida: 'mg/dL' })).toEqual([
      400,
      'A unidade informada não é a unidade padrão deste exame (%). Digite o valor já nessa unidade: a API não converte valores automaticamente.',
    ])
    // Unidade que não é texto: o model binding recusa antes do handler, sem código.
    expect(familia.post(caminho, { decisao: 'corrigido', valorCorrigido: 5.1, unidadeCorrigida: 1 }).status).toBe(400)
    expect(titulo({ decisao: 'corrigido', valorCorrigido: 5.1, unidadeCorrigida: ' % ' })).toEqual([204, null])
    // "Não é exame" e "certo" não pedem unidade.
    expect(titulo({ decisao: 'nao_e_exame' })).toEqual([204, null])
  })

  it('no back da demonstração a unidade vem no item (R4-1) e o campo a mais é ignorado', () => {
    const { familia, itens } = prepararLaudo('barrado', TEMPOS.pronta, 'demonstracao')
    const glicada = itens().find((i) => i.situacao === 'confirmar')
    expect(glicada).toMatchObject({ unidadePadrao: '%', valorPadrao: null })
    expect(familia.post(`/readings/${glicada?.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 5.1 }).status).toBe(204)
    expect(familia.post(`/readings/${glicada?.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 5.1, unidadeCorrigida: 'mg/dL' }).status).toBe(204)
  })

  it('item sem exame reconhecido só aceita nao_e_exame', () => {
    const { familia, documentId, itens } = prepararLaudo('nao-reconhecido')
    const idade = itens().find((i) => i.exameId === null)
    if (!idade) throw new Error('item sem exame ausente')
    expect(idade.motivos).toEqual(['nome_nao_reconhecido', 'valor_nao_numerico'])
    const caminho = `/readings/${idade.readingId}/decision`
    expect(erro(familia, caminho, { decisao: 'certo' })).toEqual([400, DECISAO_INVALIDA])
    const corrigido = familia.post(caminho, { decisao: 'corrigido', valorCorrigido: 6 })
    expect(semTraceId(corrigido)['title']).toBe('O exame deste item não foi reconhecido: marque que não é exame.')
    expect(familia.post(caminho, { decisao: 'nao_e_exame' }).status).toBe(204)
    expect(familia.post(`/documents/${documentId}/pages/1/confirm`, {}).json()).toEqual({ resultados: 17 })
  })

  it('unidade padrão nula: não aceita "certo"; o valor corrigido entra na unidade padrão', () => {
    const { familia, documentId, itens } = prepararLaudo('sem-unidade')
    const leucocitos = itens().find((i) => i.exameId === 'leucocitos')
    expect(leucocitos).toMatchObject({ situacao: 'confirmar', valorPadrao: null, unidadePadrao: null, motivos: ['unidade_incompativel'] })
    const caminho = `/readings/${leucocitos?.readingId}/decision`
    expect(erro(familia, caminho, { decisao: 'certo' })).toEqual([400, DECISAO_INVALIDA])
    expect(familia.post(caminho, { decisao: 'corrigido', valorCorrigido: 5210, unidadeCorrigida: '/mm³' }).status).toBe(204)
    expect(familia.post(`/documents/${documentId}/pages/1/confirm`, {}).status).toBe(201)
    const serie = familia.get(`/children/${CRIANCA.childId}/exams/leucocitos/series`).json()
    // O primeiro ponto é o do mesmo laudo no estado base, enviado pela médica; o segundo, o corrigido agora.
    expect(serie).toMatchObject({ unidade: '/mm³' })
    expect(serie.pontos.map((p: { dataColeta: string; valor: number; documentId: string }) => [p.dataColeta, p.valor, p.documentId === documentId])).toEqual([
      ['2024-08-12', 5210, false],
      ['2024-08-12', 5210, true],
    ])
  })

  it('só quem enviou decide (os outros recebem 404); página confirmada dá 409 antes de olhar o corpo', () => {
    const { duplo, familia, documentId, itens } = prepararLaudo('tudo-certo')
    const primeiro = itens()[0]
    const medica = entrar(duplo.nucleo, 'medica')
    expect(medica.get(`/documents/${documentId}/readings`).status).toBe(200)
    expect(medica.post(`/readings/${primeiro?.readingId}/decision`, { decisao: 'certo' }).status).toBe(404)
    expect(medica.post(`/documents/${documentId}/pages/1/confirm`, {}).status).toBe(404)
    expect(entrar(duplo.nucleo, 'escola').post(`/readings/${primeiro?.readingId}/decision`, { decisao: 'certo' }).status).toBe(404)

    // tudo-certo: nada em dúvida, mas a página ainda precisa ser confirmada.
    expect(itens().every((i) => i.situacao === 'aceitar')).toBe(true)
    expect(familia.get(`/documents/${documentId}`).json().status).toBe('aguardando_conferencia')
    expect(familia.post(`/documents/${documentId}/pages/1/confirm`, {}).json()).toEqual({ resultados: 14 })
    expect(erro(familia, `/readings/${primeiro?.readingId}/decision`, { decisao: 'talvez' })).toEqual([
      409,
      'https://sanduleak.local/erros/pagina_ja_confirmada',
    ])
  })

  it('corpo quebrado é 400 do framework e corpo que não é JSON é 415, antes do filtro de criança', () => {
    const { familia, itens } = prepararLaudo('barrado')
    const caminho = `/readings/${itens()[0]?.readingId}/decision`
    const quebrado = familia.pedir('POST', caminho, {
      corpo: Buffer.from('{"decisao":'),
      cabecalhos: { 'content-type': 'application/json' },
    })
    expect([quebrado.status, quebrado.json().title]).toEqual([400, 'Bad Request'])
    const texto = familia.pedir('POST', caminho, { corpo: Buffer.from('decisao=certo'), cabecalhos: { 'content-type': 'text/plain' } })
    expect([texto.status, texto.json().title]).toEqual([415, 'Unsupported Media Type'])
    const naoExiste = familia.pedir('POST', '/readings/01926a00-0000-7000-8000-00000000dead/decision', { corpo: Buffer.from('{') , cabecalhos: { 'content-type': 'application/json' } })
    expect(naoExiste.status).toBe(400)
  })
})

describe('confirmação da página', () => {
  it('data da coleta que não veio como "aceitar" vem no corpo, ou 400 data_coleta_obrigatoria', () => {
    const { familia, documentId } = prepararLaudo('sem-data')
    const leituras = familia.get(`/documents/${documentId}/readings`).json()
    expect(leituras.dataColeta).toEqual({ valor: null, situacao: 'confirmar', motivos: ['sem_data_de_coleta'] })
    const caminho = `/documents/${documentId}/pages/1/confirm`
    expect(erro(familia, caminho, {})).toEqual([400, 'https://sanduleak.local/erros/data_coleta_obrigatoria'])
    expect(erro(familia, caminho, { dataColeta: '2099-01-01' })).toEqual([400, 'https://sanduleak.local/erros/data_coleta_obrigatoria'])
    expect(erro(familia, caminho, { dataColeta: '12/08/2024' })).toEqual([400, 'https://sanduleak.local/erros/data_coleta_obrigatoria'])
    expect(familia.post(caminho, { dataColeta: '2024-08-12' }).status).toBe(201)
    const pontos = familia.get(`/children/${CRIANCA.childId}/exams/hemoglobina/series`).json().pontos
    expect(pontos.map((p: { dataColeta: string }) => p.dataColeta)).toEqual(['2023-04-11', '2023-10-17', '2024-08-12', '2024-08-12'])
  })

  it('página inteira em dúvida: cada item precisa de decisão antes de confirmar', () => {
    const { familia, documentId, itens } = prepararLaudo('pagina-inteira')
    const lista = itens()
    expect(lista).toHaveLength(17)
    expect(lista.every((i) => i.situacao === 'confirmar' && i.valorPadrao === null && i.unidadePadrao === null)).toBe(true)
    const contagem = (motivo: string) => lista.filter((i) => i.motivos.includes(motivo)).length
    expect([contagem('pagina_suspeita'), contagem('fora_da_faixa_plausivel'), contagem('unidade_incompativel')]).toEqual([14, 2, 1])

    const caminho = `/documents/${documentId}/pages/1/confirm`
    const [primeiro, ...resto] = lista
    familia.post(`/readings/${primeiro?.readingId}/decision`, { decisao: 'nao_e_exame' })
    expect(erro(familia, caminho, {})).toEqual([409, 'https://sanduleak.local/erros/decisoes_pendentes'])
    for (const item of resto) {
      const unidadeCorrigida = exameDoCatalogo(item.exameId)?.unidadePadrao
      expect(familia.post(`/readings/${item.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 1, unidadeCorrigida }).status).toBe(204)
    }
    expect(familia.post(caminho, {}).json()).toEqual({ resultados: 16 })
    const linha = familia.get(`/children/${CRIANCA.childId}/timeline`).json()
    expect(linha.items[0]).toMatchObject({ tipo: 'exame', status: 'conferido', documentId })
  })

  it('página que não está pronta é 404', () => {
    const { familia, documentId } = prepararLaudo('preso', 60 * 60_000)
    expect(familia.get(`/documents/${documentId}`).json().status).toBe('lendo')
    expect(familia.post(`/documents/${documentId}/pages/1/confirm`, {}).status).toBe(404)
    expect(familia.post(`/documents/${documentId}/pages/2/confirm`, {}).status).toBe(404)
  })
})
