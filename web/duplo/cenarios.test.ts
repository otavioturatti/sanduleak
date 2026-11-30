// Cada cenário de envio anda até onde deve, e as rotas de controle do duplo fazem o que o LEIA.md promete.
// Os cenários que testam o comportamento do back de hoje (confirmação por página, recusado fora da linha do tempo,
// laudo sem dúvida que ainda pede confirmação) rodam com as lacunas desligadas; o back corrigido está em lacunas.test.ts.
import { describe, expect, it } from 'vitest'
import { CENARIOS, CRIANCA, NOMES_DOS_CENARIOS, PESSOAS, TEMPOS } from './cenarios.ts'
import { Cliente, caixa, entrar, enviarLaudo, novoDuplo, pdfFicticio } from './teste-apoio.ts'

const UMA_HORA = 60 * 60_000

function comFamilia(opcoes: Parameters<typeof novoDuplo>[0] = {}) {
  const duplo = novoDuplo(opcoes)
  return { duplo, familia: entrar(duplo.nucleo, 'familia') }
}

describe('cenários de envio', () => {
  it('a lista exportada bate com as definições', () => {
    expect(CENARIOS.map((c) => c.nome)).toEqual([...NOMES_DOS_CENARIOS])
  })

  it('recusado: para na limpeza com o código de recusa; na linha do tempo só no back da dev, para quem enviou', () => {
    const { duplo, familia } = comFamilia({ lacunas: false })
    familia.post('/__duplo/proximo-envio', { cenario: 'recusado', recusa: 'senha_de_abertura' })
    const id = familia.post(`/children/${CRIANCA.childId}/documents`, pdfFicticio(), { cabecalhos: { 'content-type': 'application/pdf' } }).json().documentId
    duplo.avancar(TEMPOS.limpando)
    expect(familia.get(`/documents/${id}`).json().status).toBe('limpando')
    duplo.avancar(UMA_HORA)
    const doc = familia.get(`/documents/${id}`).json()
    expect(doc).toMatchObject({ status: 'recusado', recusa: 'senha_de_abertura', totalDePaginas: null, paginas: [], cabecalho: null })
    expect(familia.get(`/documents/${id}/pages/1`).status).toBe(404)
    expect(familia.get(`/documents/${id}/readings`).json()).toEqual({ nomeConfere: null, dataColeta: null, paginas: [] })
    // Back da dev (LinhaDoTempo.cs:57,62-63): o recusado fica na linha de quem enviou, para sempre, com o motivo.
    // Bem depois dos 7 dias que o duplo dá no corrigido (a sessão dura 30).
    duplo.avancar(20 * 24 * UMA_HORA)
    const linha = familia.get(`/children/${CRIANCA.childId}/timeline`).json()
    expect(linha.items.find((r: { documentId: string }) => r.documentId === id)).toMatchObject({
      tipo: 'documento',
      status: 'recusado',
      recusa: 'senha_de_abertura',
      origem: 'familia',
      podeConferir: true,
    })
    expect(entrar(duplo.nucleo, 'medica').get(`/children/${CRIANCA.childId}/timeline`).json().items.some((r: { documentId: string }) => r.documentId === id)).toBe(false)
    // Back da demonstração: o recusado não aparece.
    familia.post('/__duplo/reiniciar', { lacunas: false, back: 'demonstracao' })
    const demonstracao = entrar(duplo.nucleo, 'familia')
    demonstracao.post('/__duplo/proximo-envio', { cenario: 'recusado' })
    const outro = demonstracao.post(`/children/${CRIANCA.childId}/documents`, pdfFicticio(), { cabecalhos: { 'content-type': 'application/pdf' } }).json().documentId
    duplo.avancar(UMA_HORA)
    expect(demonstracao.get(`/documents/${outro}`).json().status).toBe('recusado')
    const daDemonstracao = demonstracao.get(`/children/${CRIANCA.childId}/timeline`).json()
    expect(daDemonstracao.items.some((r: { documentId: string }) => r.documentId === outro)).toBe(false)
  })

  it('sem-leitura: vira sem_leitura_automatica e aceita um registro à mão, uma vez', () => {
    const { duplo, familia } = comFamilia({ lacunas: false })
    const id = enviarLaudo(familia, CRIANCA.childId, 'sem-leitura')
    duplo.avancar(TEMPOS.pronta)
    expect(familia.get(`/documents/${id}`).json()).toMatchObject({
      status: 'sem_leitura_automatica',
      paginas: [{ numero: 1, estado: 'falhou', confirmada: false }],
      cabecalho: { laboratorio: null, dataColeta: null, situacaoDataColeta: null, dataLiberacao: null },
    })
    const antes = familia.get(`/children/${CRIANCA.childId}/timeline`).json().items[0]
    expect(antes).toMatchObject({ tipo: 'documento', status: 'sem_leitura_automatica', documentId: id })
    const caminho = `/documents/${id}/manual`
    expect(familia.post(caminho, { data: '2099-01-01', tipo: 'Receita' }).status).toBe(400)
    expect(familia.post(caminho, { data: '2024-05-02', tipo: 'Receita' }).status).toBe(201)
    expect(familia.post(caminho, { data: '2024-05-02', tipo: 'Receita' }).json().type).toBe(
      'https://sanduleak.local/erros/documento_com_leitura',
    )
    const depois = familia.get(`/children/${CRIANCA.childId}/timeline`).json().items[0]
    expect(depois).toMatchObject({ tipo: 'manual', status: 'sem_leitura_automatica', dataInformada: '2024-05-02', tipoInformado: 'Receita' })
  })

  it('registro à mão em documento com leitura: 409 documento_com_leitura', () => {
    const { duplo, familia } = comFamilia()
    const id = enviarLaudo(familia, CRIANCA.childId, 'tudo-certo')
    duplo.avancar(TEMPOS.pronta)
    expect(familia.post(`/documents/${id}/manual`, { data: '2024-05-02', tipo: 'Receita' }).status).toBe(409)
  })

  it('preso: continua lendo depois de um dia inteiro', () => {
    const { duplo, familia } = comFamilia()
    const id = enviarLaudo(familia, CRIANCA.childId, 'preso')
    duplo.avancar(24 * UMA_HORA)
    expect(familia.get(`/documents/${id}`).json()).toMatchObject({ status: 'lendo', paginas: [{ estado: 'lendo' }] })
  })

  it('duas-paginas: confirma a página 1 enquanto a 2 ainda lê; conferido só depois da 2', () => {
    const { duplo, familia } = comFamilia({ lacunas: false })
    const id = enviarLaudo(familia, CRIANCA.childId, 'duas-paginas')
    duplo.avancar(TEMPOS.pronta)
    expect(familia.get(`/documents/${id}`).json()).toMatchObject({
      status: 'lendo',
      totalDePaginas: 2,
      paginas: [
        { numero: 1, estado: 'pronta', confirmada: false },
        { numero: 2, estado: 'lendo', confirmada: false },
      ],
    })
    expect(familia.get(`/documents/${id}/pages/2`).status).toBe(200)
    expect(familia.post(`/documents/${id}/pages/1/confirm`, {}).json()).toEqual({ resultados: 17 })
    expect(familia.get(`/documents/${id}`).json().status).toBe('lendo')
    duplo.avancar(TEMPOS.segundaPagina - TEMPOS.pronta)
    expect(familia.get(`/documents/${id}`).json().status).toBe('aguardando_conferencia')
    expect(familia.post(`/documents/${id}/pages/2/confirm`, {}).json()).toEqual({ resultados: 6 })
    expect(familia.get(`/documents/${id}`).json().status).toBe('conferido')
    const linha = familia.get(`/children/${CRIANCA.childId}/timeline`).json().items
    expect(linha.filter((r: { documentId: string }) => r.documentId === id)).toEqual([
      expect.objectContaining({ tipo: 'exame', status: 'conferido' }),
    ])
  })

  it('motor fora, ocupado ou falhando: o envio falha e nenhum documento nasce', () => {
    const { familia } = comFamilia()
    const antes = familia.get('/__duplo/estado').json().contagens.documentos
    const esperado = { 'motor-fora': [503, 'motor_indisponivel'], 'motor-ocupado': [503, 'motor_ocupado'], 'motor-falhou': [502, 'motor_falhou'] }
    for (const [cenario, [status, codigo]] of Object.entries(esperado)) {
      familia.post('/__duplo/proximo-envio', { cenario })
      const envio = familia.post(`/children/${CRIANCA.childId}/documents`, pdfFicticio(), { cabecalhos: { 'content-type': 'application/pdf' } })
      expect([envio.status, envio.json().type]).toEqual([status, `https://sanduleak.local/erros/${codigo}`])
    }
    expect(familia.get('/__duplo/estado').json().contagens.documentos).toBe(antes)
  })

  it('nome-diferente: nomeConfere falso, só aviso', () => {
    const { duplo, familia } = comFamilia({ lacunas: false })
    const id = enviarLaudo(familia, CRIANCA.childId, 'nome-diferente')
    duplo.avancar(TEMPOS.pronta)
    expect(familia.get(`/documents/${id}/readings`).json().nomeConfere).toBe(false)
    expect(familia.post(`/documents/${id}/pages/1/confirm`, {}).status).toBe(201)
  })

  it('sem pedido, o cenário sai do conteúdo do arquivo (laudo01, laudo02) ou é o padrão', () => {
    const { duplo, familia } = comFamilia()
    const enviar = (pista: string) =>
      familia.post(`/children/${CRIANCA.childId}/documents`, pdfFicticio(pista), { cabecalhos: { 'content-type': 'application/pdf' } }).json().documentId
    const laudo02 = enviar('crianca01_laudo02')
    const laudo01 = enviar('crianca01_laudo01')
    const qualquer = enviar('')
    duplo.avancar(TEMPOS.pronta)
    const estado = familia.get('/__duplo/estado').json().documentos
    const cenarioDe = (id: string) => estado.find((d: { documentId: string }) => d.documentId === id).cenario
    expect([cenarioDe(laudo02), cenarioDe(laudo01), cenarioDe(qualquer)]).toEqual(['tudo-certo', 'cena', 'cena'])
  })

  it('envio sem Content-Length é 411 e acima de 50 MB é 413', () => {
    const { familia } = comFamilia()
    const caminho = `/children/${CRIANCA.childId}/documents`
    const sem = familia.pedir('POST', caminho, { cabecalhos: { 'content-type': 'application/pdf' } })
    expect([sem.status, sem.json().type]).toEqual([411, 'https://sanduleak.local/erros/tamanho_ausente'])
    const grande = familia.pedir('POST', caminho, { corpo: pdfFicticio(), cabecalhos: { 'content-length': String(52_428_801) } })
    expect([grande.status, grande.json().type]).toEqual([413, 'https://sanduleak.local/erros/grande_demais'])
  })

  it('DUPLO_VELOCIDADE acelera a leitura', () => {
    const { duplo, familia } = comFamilia({ velocidade: 10, lacunas: false })
    const id = enviarLaudo(familia, CRIANCA.childId, 'tudo-certo')
    duplo.avancar(TEMPOS.pronta / 10)
    expect(familia.get(`/documents/${id}`).json().status).toBe('aguardando_conferencia')
  })
})

describe('rotas de controle', () => {
  it('relógio, reiniciar com estado e lacunas, e a caixa do mais novo ao mais antigo', () => {
    const { duplo, familia } = comFamilia()
    const controle = new Cliente(duplo.nucleo)
    const id = enviarLaudo(familia, CRIANCA.childId, 'barrado')
    expect(controle.post('/__duplo/relogio', { avancarMs: TEMPOS.pronta }, { semOrigem: true }).status).toBe(204)
    expect(familia.get(`/documents/${id}`).json().status).toBe('aguardando_conferencia')
    expect(controle.post('/__duplo/relogio', { avancarMs: -1 }).status).toBe(400)
    expect(controle.post('/__duplo/proximo-envio', { cenario: 'nao-existe' }).status).toBe(400)

    const itens = caixa(duplo.nucleo)
    expect(itens[0]?.para).toBe(PESSOAS.familia.email)
    expect(itens.map((a) => a.criadoEm)).toEqual([...itens.map((a) => a.criadoEm)].sort().reverse())

    expect(controle.post('/__duplo/reiniciar', { estado: 'vazio', lacunas: false }).status).toBe(204)
    expect(caixa(duplo.nucleo)).toEqual([])
    expect(familia.get('/me/children').status).toBe(401)
    const nova = entrar(duplo.nucleo, 'familia')
    expect(nova.get('/me/children').json()).toEqual({ items: [], nextCursor: null })
    // Sem as lacunas, o padrão é o back da dev, que tem "quem sou eu" desde d4f1cdb.
    expect(nova.get('/me').status).toBe(200)
    const estado = controle.get('/__duplo/estado').json()
    expect(estado).toMatchObject({ estado: 'vazio', lacunas: false, back: 'dev', relogio: { adiantadoMs: 0 } })
    // O back da demonstração não tem a rota: 404 do roteamento.
    expect(controle.post('/__duplo/reiniciar', { lacunas: false, back: 'demonstracao' }).status).toBe(204)
    expect(entrar(duplo.nucleo, 'familia').get('/me').json()).toMatchObject({ status: 404, title: 'Not Found' })
    expect(controle.get('/__duplo/estado').json()).toMatchObject({ lacunas: false, back: 'demonstracao' })
    expect(controle.post('/__duplo/reiniciar', { back: 'outro' }).status).toBe(400)

    expect(controle.post('/__duplo/reiniciar').status).toBe(204)
    expect(entrar(duplo.nucleo, 'familia').get('/me').status).toBe(200)
    expect(controle.post('/__duplo/reiniciar', { estado: 'outro' }).status).toBe(400)
  })

  it('o estado base traz a criança aprovada, a linha do tempo das maquetes, dois avisos e o cartão "sobre"', () => {
    const { familia } = comFamilia()
    expect(familia.get('/me/children').json().items).toEqual([
      {
        childId: CRIANCA.childId,
        nome: CRIANCA.nome,
        perfil: 'responsavel',
        nivel: null,
        vinculo: 'aprovado',
        dataNascimento: CRIANCA.dataNascimento,
        laudosAConferir: 0,
      },
    ])
    const exames = familia.get(`/children/${CRIANCA.childId}/exams`).json().items
    expect(exames).toHaveLength(14)
    expect(exames.filter((x: { coletas: number }) => x.coletas === 3).map((x: { exameId: string }) => x.exameId)).toEqual([
      'colesterol_total',
      'glicose_jejum',
      'hemoglobina',
      'hemoglobina_glicada',
    ])
    const glicada = familia.get(`/children/${CRIANCA.childId}/exams/hemoglobina_glicada/series`).json().pontos
    expect(glicada.map((p: { valor: number }) => p.valor)).toEqual([5.2, 5, 5.4])
    const linha = familia.get(`/children/${CRIANCA.childId}/timeline`).json().items
    expect(linha.map((r: { tipo: string; dataDoDocumento: string }) => [r.tipo, r.dataDoDocumento])).toEqual([
      ['manual', '2025-09-05'],
      ['exame', '2024-08-12'],
      ['exame', '2023-10-17'],
      ['exame', '2023-04-11'],
    ])
    expect(familia.get(`/children/${CRIANCA.childId}/alerts`).json().items).toHaveLength(2)
    expect(familia.get(`/children/${CRIANCA.childId}/about`).json().conteudo).toMatch(/^Comunicação: Frases curtas/)
    const deOutro = familia.get(`/children/${CRIANCA.childId}/alerts`).json().items.find((a: { origem: string }) => a.origem === 'profissional')
    expect(familia.post(`/alerts/${deOutro.alertId}/ack`).status).toBe(204)
  })

  it('as contas de teste: a médica com oito crianças (duas com laudo esperando) e a conta nova sem nenhuma', () => {
    const duplo = novoDuplo()
    const criancas = entrar(duplo.nucleo, 'medica').get('/me/children').json().items
    expect(criancas).toHaveLength(8)
    expect(criancas.filter((c: { laudosAConferir: number }) => c.laudosAConferir > 0).map((c: { nome: string; laudosAConferir: number }) => [c.nome, c.laudosAConferir])).toEqual([
      ['Benício Pedrassi Ervedal', 1],
      ['Leocádia Morvante Isquel', 2],
    ])
    expect(entrar(duplo.nucleo, 'nova').get('/me/children').json().items).toEqual([])
    expect(entrar(duplo.nucleo, 'nova').get('/me').json()).toMatchObject({ tipoDeConta: 'responsavel', nome: null })
    expect(entrar(duplo.nucleo, 'profissional').get('/me').json()).toMatchObject({ nome: 'Taíssa Moreira Valente', verificado: false })
  })
})
