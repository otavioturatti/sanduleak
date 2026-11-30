// O back corrigido (lacunas ligadas): o que as telas contam receber depois dos pedidos de 28/11/2026
// (maquetes/revisao/rodada-2.md). Cada caso diz a decisão ou o pedido que ele cobre.
import * as v from 'valibot'
import { describe, expect, it } from 'vitest'
import { chavesDesconhecidas } from '../contrato/estrito.ts'
import * as e from '../contrato/esquemas.ts'
import { CRIANCA, OUTRAS_CRIANCAS, PESSOAS, TEMPOS } from './cenarios.ts'
import { IDS_DO_ESTADO_BASE } from './estado-inicial.ts'
import { Cliente, confirmarCodigoDoDia, entrar, enviarLaudo, novoDuplo, pdfFicticio } from './teste-apoio.ts'

const filho = CRIANCA.childId
const DIA = 24 * 60 * 60_000

function validar<T extends v.GenericSchema>(esquema: T, bruto: unknown): v.InferOutput<T> {
  const resultado = v.safeParse(esquema, bruto)
  expect(resultado.success, JSON.stringify(resultado.issues?.slice(0, 2))).toBe(true)
  if (!resultado.success) throw new Error('fora do contrato')
  expect(chavesDesconhecidas(bruto, resultado.output)).toEqual([])
  return resultado.output
}

function leituras(cliente: Cliente, documentId: string): e.Leituras {
  return validar(e.Leituras, cliente.get(`/documents/${documentId}/readings`).json())
}

function documento(cliente: Cliente, documentId: string): e.Documento {
  return validar(e.Documento, cliente.get(`/documents/${documentId}`).json())
}

function linha(cliente: Cliente, childId: string = filho): e.Registro[] {
  return validar(e.LinhaDoTempo, cliente.get(`/children/${childId}/timeline`).json()).items
}

describe('a cena do vídeo (decisão 2: uma confirmação por laudo)', () => {
  it('2 páginas, 2 dúvidas na 1; confirmado com 5,1 e GAMA GT fora da curva: 22 em Exames e 1 sem gráfico', () => {
    const duplo = novoDuplo()
    const medica = entrar(duplo.nucleo, 'medica')
    const id = enviarLaudo(medica, filho, 'cena')
    duplo.avancar(TEMPOS.pronta)
    expect(documento(medica, id)).toMatchObject({
      status: 'lendo',
      totalDePaginas: 2,
      paginas: [
        { numero: 1, estado: 'pronta', confirmada: false },
        { numero: 2, estado: 'lendo', confirmada: false },
      ],
    })
    // Antes de a página 2 terminar, o laudo não confirma.
    expect(medica.post(`/documents/${id}/confirm`, {}).status).toBe(404)
    duplo.avancar(TEMPOS.segundaPaginaDaCena - TEMPOS.pronta)
    const lido = leituras(medica, id)
    expect(lido.paginas.map((p) => p.itens.length)).toEqual([17, 6])
    const duvidas = lido.paginas.flatMap((p) => p.itens).filter((i) => i.situacao === 'confirmar')
    expect(duvidas.map((i) => [i.impresso.exame, i.exameId, i.valor, i.motivos])).toEqual([
      ['HEMOGLOBINA GLICADA (HbA1c)', 'hemoglobina_glicada', 51, ['fora_da_faixa_plausivel']],
      ['GAMA GT', null, 12, ['nome_nao_reconhecido']],
    ])
    const [glicada, gamaGt] = duvidas
    if (!glicada || !gamaGt) throw new Error('dúvidas ausentes')
    // Branch de correções (R4-1): a unidade em que o valor entra vem também no item em dúvida.
    expect(glicada).toMatchObject({ unidadePadrao: '%', valorPadrao: null, fatorDoPapel: 1, casasDecimais: 1 })
    expect(glicada.impresso.referencia).toBe('4,0 a 5,6 %')

    const registro = linha(medica).find((r) => r.documentId === id)
    expect(registro).toMatchObject({ status: 'aguardando', itensAConferir: 2, podeConferir: true, enviadoPorVoce: true, origem: 'profissional' })
    expect(registro?.miniatura).toMatch(/^data:image\/png;base64,/)

    expect(medica.post(`/documents/${id}/confirm`, {}).json().type).toBe('https://sanduleak.local/erros/decisoes_pendentes')
    expect(medica.post(`/readings/${glicada.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 5.1, unidadeCorrigida: '%' }).status).toBe(204)
    expect(medica.post(`/readings/${gamaGt.readingId}/decision`, { decisao: 'nao_e_exame' }).status).toBe(204)
    expect(validar(e.PaginaConfirmada, medica.post(`/documents/${id}/confirm`, {}).json())).toEqual({ resultados: 22 })
    expect(medica.post(`/documents/${id}/confirm`, {}).json().type).toBe('https://sanduleak.local/erros/pagina_ja_confirmada')

    const conferido = documento(medica, id)
    expect(conferido).toMatchObject({ status: 'conferido', podeConferir: false, podeDescartar: false })
    expect(conferido.conferencias).toEqual([{ userId: PESSOAS.medica.userId, origem: 'profissional', em: expect.any(String) }])
    const pontos = validar(e.Serie, medica.get(`/children/${filho}/exams/hemoglobina_glicada/series`).json()).pontos
    expect(pontos.map((p) => [p.dataColeta, p.valor])).toEqual([
      ['2023-04-11', 5.2],
      ['2023-10-17', 5],
      ['2024-03-19', 5.1],
      ['2024-08-12', 5.4],
    ])
    expect(pontos[2]).toMatchObject({ origem: 'profissional', enviadoPor: PESSOAS.medica.userId, podeAbrir: true, podeBaixar: true })
  })
})

describe('leitura e conferência no back corrigido', () => {
  it('decisão 1: laudo lido sem nenhuma dúvida entra conferido, sem toque (no back de hoje, espera a confirmação)', () => {
    for (const lacunas of [true, false]) {
      const duplo = novoDuplo({ lacunas })
      const familia = entrar(duplo.nucleo, 'familia')
      const id = enviarLaudo(familia, filho, 'tudo-certo')
      duplo.avancar(TEMPOS.pronta)
      expect(familia.get(`/documents/${id}`).json().status, `lacunas ${lacunas}`).toBe(lacunas ? 'conferido' : 'aguardando_conferencia')
    }
    // Sem data, nome que não confere ou dúvida: espera a pessoa.
    const duplo = novoDuplo()
    const familia = entrar(duplo.nucleo, 'familia')
    const ids = ['sem-data', 'nome-diferente', 'cena'].map((c) => enviarLaudo(familia, filho, c))
    duplo.avancar(TEMPOS.segundaPaginaDaCena)
    expect(ids.map((id) => familia.get(`/documents/${id}`).json().status)).toEqual(Array(3).fill('aguardando_conferencia'))
  })

  it('decisão 5: a unidade do papel e o fator para a unidade de Exames (323 x10³/µL fica 323.000 /mm³)', () => {
    const duplo = novoDuplo()
    const familia = entrar(duplo.nucleo, 'familia')
    const id = enviarLaudo(familia, filho, 'unidade')
    duplo.avancar(TEMPOS.pronta)
    const itens = leituras(familia, id).paginas.flatMap((p) => p.itens)
    const plaquetas = itens.find((i) => i.exameId === 'plaquetas')
    expect(plaquetas).toMatchObject({
      situacao: 'confirmar',
      valor: 353,
      impresso: { valor: '353', unidade: 'x10³/µL' },
      unidadePadrao: '/mm³',
      fatorDoPapel: 1000,
      casasDecimais: 0,
    })
    expect(itens.find((i) => i.exameId === 'leucocitos')).toMatchObject({ situacao: 'aceitar', fatorDoPapel: 1000 })
    familia.post(`/readings/${plaquetas?.readingId}/decision`, { decisao: 'corrigido', valorCorrigido: 323 * 1000, unidadeCorrigida: '/mm³' })
    expect(familia.post(`/documents/${id}/confirm`, {}).json()).toEqual({ resultados: 14 })
    const pontos = familia.get(`/children/${filho}/exams/plaquetas/series`).json().pontos
    expect(pontos.map((p: { valor: number }) => p.valor)).toEqual([323000, 323000])
  })

  it('sem data da coleta: a data vai na confirmação do laudo e fica gravada nele', () => {
    const duplo = novoDuplo()
    const familia = entrar(duplo.nucleo, 'familia')
    const id = enviarLaudo(familia, filho, 'sem-data')
    duplo.avancar(TEMPOS.pronta)
    expect(familia.post(`/documents/${id}/confirm`, {}).json().type).toBe('https://sanduleak.local/erros/data_coleta_obrigatoria')
    expect(familia.post(`/documents/${id}/confirm`, { dataColeta: '2024-08-12' }).status).toBe(201)
    expect(documento(familia, id).cabecalho).toMatchObject({ dataColeta: '2024-08-12', situacaoDataColeta: 'aceitar' })
    expect(linha(familia).find((r) => r.documentId === id)).toMatchObject({ dataDoDocumento: '2024-08-12', status: 'conferido' })
  })

  it('descartar (rota de d4f1cdb): a família, qualquer um; os outros, o que enviaram; só antes de confirmar', () => {
    const duplo = novoDuplo()
    const familia = entrar(duplo.nucleo, 'familia')
    const medica = entrar(duplo.nucleo, 'medica')
    const id = enviarLaudo(familia, filho, 'nome-diferente')
    duplo.avancar(TEMPOS.pronta)
    expect(leituras(familia, id).nomeConfere).toBe(false)
    expect(documento(familia, id).podeDescartar).toBe(true)
    expect(documento(medica, id).podeDescartar).toBe(false)
    expect(medica.post(`/documents/${id}/discard`).status).toBe(404)
    expect(familia.post(`/documents/${id}/discard`).status).toBe(204)
    // Descartado: 404 em toda rota, fora da linha do tempo; descartar de novo é 409, como no back.
    expect(familia.get(`/documents/${id}`).status).toBe(404)
    expect(familia.get(`/documents/${id}/readings`).status).toBe(404)
    expect(familia.get(`/documents/${id}/pages/1`).status).toBe(404)
    expect(linha(familia).some((r) => r.documentId === id)).toBe(false)
    expect(familia.post(`/documents/${id}/discard`).json().type).toBe('https://sanduleak.local/erros/pagina_ja_confirmada')
    expect(familia.post(`/documents/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}/discard`).json().type).toBe(
      'https://sanduleak.local/erros/pagina_ja_confirmada',
    )
    // A família descarta o laudo que a médica enviou por engano; a escola não descarta nada.
    const daMedica = enviarLaudo(medica, filho, 'cena')
    duplo.avancar(TEMPOS.pronta)
    expect(documento(familia, daMedica).podeDescartar).toBe(true)
    expect(entrar(duplo.nucleo, 'escola').post(`/documents/${daMedica}/discard`).status).toBe(404)
    expect(familia.post(`/documents/${daMedica}/discard`).status).toBe(204)
    expect(medica.get(`/documents/${daMedica}`).status).toBe(404)
  })

  it('recusado: aparece no alto para quem enviou, com o motivo, por 7 dias; os outros não veem', () => {
    const duplo = novoDuplo()
    const medica = entrar(duplo.nucleo, 'medica')
    const familia = entrar(duplo.nucleo, 'familia')
    medica.post('/__duplo/proximo-envio', { cenario: 'recusado', recusa: 'senha_de_abertura' })
    const id = medica.post(`/children/${filho}/documents`, pdfFicticio(), { cabecalhos: { 'content-type': 'application/pdf' } }).json().documentId
    duplo.avancar(TEMPOS.pronta)
    expect(linha(medica)[0]).toMatchObject({ documentId: id, status: 'recusado', recusa: 'senha_de_abertura', dataDoDocumento: null })
    expect(linha(familia).some((r) => r.documentId === id)).toBe(false)
    duplo.avancar(8 * DIA)
    expect(linha(medica).some((r) => r.documentId === id)).toBe(false)
  })
})

describe('o laudo da família e o médico (decisão 3)', () => {
  it('"Conferir também": a médica vê a página, confere, e o registro passa a dizer as duas conferências', () => {
    const duplo = novoDuplo()
    const medica = entrar(duplo.nucleo, 'medica')
    const outubro = IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro
    const antes = linha(medica).find((r) => r.documentId === outubro)
    expect(antes).toMatchObject({ origem: 'familia', podeConferirTambem: true, podeAbrir: true, podeBaixar: false })
    expect(documento(medica, outubro)).toMatchObject({ childId: filho, podeMudarDepoisDaFamilia: true })
    expect(antes?.conferencias?.map((c) => c.origem)).toEqual(['familia'])
    expect(medica.get(`/documents/${outubro}/pages/1`).status).toBe(200)
    const lista = () => medica.get('/me/children').json().items.find((c: { childId: string }) => c.childId === filho)
    expect(lista().laudosAConferir).toBe(1)

    expect(medica.post(`/documents/${outubro}/validate`).status).toBe(204)
    const depois = documento(medica, outubro)
    expect(depois).toMatchObject({ podeConferirTambem: false, podeMudarDepoisDaFamilia: false })
    expect(depois.conferencias?.map((c) => [c.userId, c.origem])).toEqual([
      [PESSOAS.familia.userId, 'familia'],
      [PESSOAS.medica.userId, 'profissional'],
    ])
    expect(lista().laudosAConferir).toBe(0)
    const ponto = medica.get(`/children/${filho}/exams/glicose_jejum/series`).json().pontos.find((p: { documentId: string }) => p.documentId === outubro)
    expect(ponto.conferencias.map((c: { origem: string }) => c.origem)).toEqual(['familia', 'profissional'])

    // Laudo de profissional: 409. Quem não é médico nível tudo: 404.
    expect(medica.post(`/documents/${IDS_DO_ESTADO_BASE.documentoDaLumeral}/validate`).json().type).toBe(
      'https://sanduleak.local/erros/documento_de_profissional',
    )
    expect(entrar(duplo.nucleo, 'familia').post(`/documents/${outubro}/validate`).status).toBe(404)
  })

  it('decisão 4: a linha do tempo segue a data do documento; o dia em que entrou continua em "data"', () => {
    const duplo = novoDuplo()
    const medica = entrar(duplo.nucleo, 'medica')
    const id = enviarLaudo(medica, filho, 'cena')
    duplo.avancar(TEMPOS.segundaPaginaDaCena)
    const itens = linha(medica)
    expect(itens.map((r) => r.dataDoDocumento)).toEqual(['2025-09-05', '2024-08-12', '2024-03-19', '2023-10-17', '2023-04-11'])
    expect(itens[2]).toMatchObject({ documentId: id, laboratorio: 'Laboratório Quelvara de Análises Clínicas', dataColeta: '2024-03-19' })
    expect(Date.parse(itens[2]?.data ?? '')).toBeGreaterThan(Date.parse(itens[1]?.data ?? ''))
  })
})

describe('quem sou eu, crianças, pessoas e escola', () => {
  it('a lista de crianças traz o nascimento e a pendência; a conta de outra criança vê o próprio nome impresso', () => {
    const duplo = novoDuplo()
    const medica = entrar(duplo.nucleo, 'medica')
    const leocadia = OUTRAS_CRIANCAS[0]
    const daLista = medica.get('/me/children').json().items.find((c: { childId: string }) => c.childId === leocadia.childId)
    expect(daLista).toMatchObject({ perfil: 'profissional_tudo', dataNascimento: leocadia.dataNascimento, laudosAConferir: 2 })
    const pendente = linha(medica, leocadia.childId)[0]
    expect(pendente).toMatchObject({ status: 'aguardando', podeConferir: true })
    expect(leituras(medica, pendente?.documentId ?? '').nomeConfere).toBe(true)
  })

  it('pessoas: a família e a médica veem os nomes; a escola e o nível essencial, só os grupos', () => {
    const duplo = novoDuplo()
    const nomes = (chave: 'familia' | 'medica' | 'escola' | 'profissional') =>
      validar(e.Pessoas, entrar(duplo.nucleo, chave).get(`/children/${filho}/people`).json())
        .items.filter((p) => p.ativo)
        .map((p) => [p.papel, p.nome])
    expect(nomes('medica')).toContainEqual(['escola', 'Escola Girassol de Exemplo'])
    expect(nomes('familia')).toContainEqual(['profissional', 'Taíssa Moreira Valente'])
    expect(nomes('escola')).toEqual([
      ['responsavel', null],
      ['profissional', null],
      ['profissional', null],
      ['escola', 'Escola Girassol de Exemplo'],
      ['visitante', null],
    ])
    expect(nomes('profissional')).toContainEqual(['profissional', 'Taíssa Moreira Valente'])
    expect(nomes('profissional')).toContainEqual(['profissional', null])
  })

  it('escola: a hora do ciente vem na própria rota da escola, e o aviso novo da família vem primeiro', () => {
    const duplo = novoDuplo()
    const escola = entrar(duplo.nucleo, 'escola')
    const visao = validar(e.VisaoDaEscola, escola.get(`/children/${filho}/school`).json())
    expect(visao.alertas.map((a) => [a.origem, a.lido, a.cienteEm !== null])).toEqual([
      ['familia', false, false],
      ['profissional', true, true],
    ])
    expect(escola.post(`/alerts/${IDS_DO_ESTADO_BASE.alertaDaFamilia}/ack`).status).toBe(204)
    const depois = validar(e.VisaoDaEscola, escola.get(`/children/${filho}/school`).json())
    expect(depois.alertas.every((a) => a.cienteEm !== null)).toBe(true)
  })

  it('baixar: o back corrigido confere quem pode antes de pedir o código do dia', () => {
    const lumeral = IDS_DO_ESTADO_BASE.documentoDaLumeral
    const hoje = entrar(novoDuplo({ lacunas: false }).nucleo, 'profissional')
    expect(hoje.get(`/documents/${lumeral}/download`).json().type).toBe('https://sanduleak.local/erros/codigo_do_dia')
    const duplo = novoDuplo()
    expect(entrar(duplo.nucleo, 'profissional').get(`/documents/${lumeral}/download`).status).toBe(404)
    const medica = entrar(duplo.nucleo, 'medica')
    expect(medica.get(`/documents/${lumeral}/download`).json().type).toBe('https://sanduleak.local/erros/codigo_do_dia')
    confirmarCodigoDoDia(duplo.nucleo, medica, PESSOAS.medica.celular)
    expect(medica.get(`/documents/${lumeral}/download`).status).toBe(200)
  })
})

describe('rotas de controle para as telas', () => {
  it('/__duplo/entrar abre a sessão da pessoa e leva ao destino local', () => {
    const duplo = novoDuplo()
    const navegador = new Cliente(duplo.nucleo)
    const resposta = navegador.get('/__duplo/entrar?pessoa=escola&destino=/c/x/escola')
    expect(resposta.status).toBe(302)
    expect(resposta.cabecalhos['location']).toBe('/c/x/escola')
    expect(navegador.get('/me').json()).toMatchObject({ userId: PESSOAS.escola.userId, tipoDeConta: 'escola' })
    expect(new Cliente(duplo.nucleo).get('/__duplo/entrar?pessoa=medica&destino=//fora.invalid').cabecalhos['location']).toBe('/criancas')
    expect(new Cliente(duplo.nucleo).get('/__duplo/entrar?pessoa=ninguem').status).toBe(400)
    expect(navegador.get('/__duplo/pessoas').json().items.map((p: { chave: string }) => p.chave)).toContain('nova')
  })

  it('/__duplo/laudo cria um laudo já lido ou já conferido, para a tela abrir direto', () => {
    const duplo = novoDuplo()
    const controle = new Cliente(duplo.nucleo)
    const lido = controle.post('/__duplo/laudo', { cenario: 'cena', pessoa: 'familia' })
    expect(lido.status).toBe(201)
    expect(lido.json()).toMatchObject({ childId: filho, status: 'aguardando_conferencia' })
    const familia = entrar(duplo.nucleo, 'familia')
    expect(linha(familia).find((r) => r.documentId === lido.json().documentId)).toMatchObject({ itensAConferir: 2, podeConferir: true })

    const conferido = controle.post('/__duplo/laudo', { cenario: 'cena', pessoa: 'familia', ate: 'conferido' }).json()
    expect(conferido.status).toBe('conferido')
    const medica = entrar(duplo.nucleo, 'medica')
    expect(documento(medica, conferido.documentId)).toMatchObject({ origem: 'familia', podeConferirTambem: true, podeAbrir: true })
    expect(controle.post('/__duplo/laudo', { cenario: 'cena', pessoa: 'escola' }).status).toBe(400)
    expect(controle.post('/__duplo/laudo', { cenario: 'motor-fora' }).status).toBe(400)
  })
})
