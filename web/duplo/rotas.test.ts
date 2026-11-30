// Cada rota de ROTAS com resposta de sucesso validada pelo esquema do contrato e sem chave desconhecida, nos três modos
// do duplo: corrigido (lacunas), back da dev (d4f1cdb) e back da demonstração (origin/arthur-correcoes-back). Em cada
// modo sai exatamente o que aquele back manda: no da dev, os campos de d4f1cdb e nenhum LACUNA; no da demonstração,
// nem os de d4f1cdb, e as rotas `soNaDev` dão 404. No da dev, a forma das respostas tem de ser a mesma de
// contrato/exemplos/ (gravadas do back em 27/11, com os campos de d4f1cdb acrescentados à mão em 29/11).
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import * as v from 'valibot'
import { describe, expect, it } from 'vitest'
import { chavesDesconhecidas } from '../contrato/estrito.ts'
import { ROTAS, montar, type NomeDaRota } from '../contrato/rotas.ts'
import { CRIANCA, PESSOAS, TEMPOS } from './cenarios.ts'
import type { BackVivo } from './contexto.ts'
import { IDS_DO_ESTADO_BASE } from './estado-inicial.ts'
import {
  Cliente,
  codigoDoAviso,
  confirmarCodigoDoDia,
  entrar,
  enviarLaudo,
  novoDuplo,
  tokenDoLink,
  ultimoAvisoPara,
  type Resposta,
} from './teste-apoio.ts'

interface Gravada {
  nome: NomeDaRota
  status: number
  resposta: Resposta
}

const PNG = [0x89, 0x50, 0x4e, 0x47]

/** Percorre todas as rotas do contrato até cada status de sucesso previsto. */
function passear(lacunas: boolean, back: BackVivo): Gravada[] {
  const duplo = novoDuplo({ lacunas, back })
  const { nucleo } = duplo
  const gravadas: Gravada[] = []
  const pedir = (cliente: Cliente, nome: NomeDaRota, parametros: Record<string, string | number> = {}, corpo?: unknown, cabecalhos?: Record<string, string>) => {
    const rota = ROTAS[nome]
    const resposta = cliente.pedir(rota.metodo, montar(rota.caminho, parametros), { corpo, cabecalhos })
    gravadas.push({ nome, status: resposta.status, resposta })
    return resposta
  }
  const filho = { childId: CRIANCA.childId }

  // Entrada: aparelho novo (202, código, 204), aparelho confiável (204), código do dia (202, 204).
  const familia = new Cliente(nucleo)
  pedir(familia, 'pedirLink', {}, { email: PESSOAS.familia.email, celular: PESSOAS.familia.celular })
  const token = tokenDoLink(ultimoAvisoPara(nucleo, PESSOAS.familia.email))
  pedir(familia, 'confirmarLink', {}, { token, deviceId: 'aparelho-do-passeio' })
  const codigo = codigoDoAviso(ultimoAvisoPara(nucleo, PESSOAS.familia.celular))
  pedir(familia, 'confirmarAparelho', {}, { token, deviceId: 'aparelho-do-passeio', codigo })
  const outro = new Cliente(nucleo)
  outro.post('/auth/link', { email: PESSOAS.familia.email, celular: PESSOAS.familia.celular })
  pedir(outro, 'confirmarLink', {}, { token: tokenDoLink(ultimoAvisoPara(nucleo, PESSOAS.familia.email)), deviceId: PESSOAS.familia.aparelhoConfiavel })
  pedir(familia, 'codigoDoDia', {}, {})
  pedir(familia, 'codigoDoDia', {}, { codigo: codigoDoAviso(ultimoAvisoPara(nucleo, PESSOAS.familia.celular)) })

  pedir(familia, 'eu')
  pedir(familia, 'minhasCriancas')
  const multipart = montarMultipart({ nome: 'Criança Fictícia Nova', dataNascimento: '2020-03-14' })
  pedir(familia, 'criarHistorico', {}, multipart.corpo, { 'content-type': multipart.tipo })
  pedir(familia, 'sobre', filho)
  pedir(familia, 'gravarSobre', filho, { conteudo: 'Gosta de música e de desenho.' })
  pedir(familia, 'pessoas', filho)

  // Documento: enviar o laudo 01 (barrado), acompanhar, ler, decidir, confirmar.
  familia.post('/__duplo/proximo-envio', { cenario: 'barrado' })
  const envio = pedir(familia, 'enviarDocumento', filho, pdfDoPasseio(), { 'content-type': 'application/pdf' })
  const documentId = envio.json().documentId as string
  duplo.avancar(TEMPOS.pronta)
  pedir(familia, 'documento', { documentId })
  pedir(familia, 'paginaDoDocumento', { documentId, n: 1 })
  const leituras = pedir(familia, 'leituras', { documentId }).json()
  const emDuvida = leituras.paginas[0].itens.find((i: { situacao: string }) => i.situacao === 'confirmar')
  pedir(familia, 'decidir', { readingId: emDuvida.readingId }, { decisao: 'corrigido', valorCorrigido: 5.1, unidadeCorrigida: '%' })
  pedir(familia, 'confirmarPagina', { documentId, n: 1 }, {})

  // Uma confirmação para o laudo inteiro (lacuna) e descartar um laudo ainda não confirmado (lacuna).
  const cena = enviarLaudo(familia, CRIANCA.childId, 'cena')
  duplo.avancar(TEMPOS.segundaPaginaDaCena)
  const daCena = familia.get(`/documents/${cena}/readings`).json().paginas.flatMap((p: { itens: { readingId: string; exameId: string | null; situacao: string }[] }) => p.itens)
  for (const item of daCena.filter((i: { situacao: string }) => i.situacao === 'confirmar')) {
    familia.post(
      `/readings/${item.readingId}/decision`,
      item.exameId === null ? { decisao: 'nao_e_exame' } : { decisao: 'corrigido', valorCorrigido: 5.1, unidadeCorrigida: '%' },
    )
  }
  pedir(familia, 'confirmarLaudo', { documentId: cena }, {})
  const paraDescartar = enviarLaudo(familia, CRIANCA.childId, 'barrado')
  duplo.avancar(TEMPOS.pronta)
  pedir(familia, 'descartarLaudo', { documentId: paraDescartar })

  // Sem leitura automática: registro à mão.
  const semLeitura = enviarLaudo(familia, CRIANCA.childId, 'sem-leitura')
  duplo.avancar(TEMPOS.pronta)
  pedir(familia, 'registrarManual', { documentId: semLeitura }, { data: '2024-05-02', tipo: 'Receita' })

  pedir(familia, 'exames', filho)
  pedir(familia, 'serie', { ...filho, exameId: 'hemoglobina_glicada' })
  pedir(familia, 'series', filho)
  pedir(familia, 'linhaDoTempo', filho)
  pedir(familia, 'alertas', filho)
  pedir(familia, 'ciente', { alertId: IDS_DO_ESTADO_BASE.alerta })
  pedir(familia, 'visaoDaEscola', filho)
  pedir(familia, 'baixarCopiaLimpa', { documentId })
  pedir(familia, 'baixarLinhaDoTempo', filho)

  const escola = entrar(nucleo, 'escola')
  pedir(escola, 'escreverObservacao', filho, { tema: 'rotina', texto: 'Participou bem.' })
  pedir(escola, 'visaoDaEscola', filho)
  const medica = entrar(nucleo, 'medica')
  confirmarCodigoDoDia(nucleo, medica, PESSOAS.medica.celular)
  pedir(medica, 'documento', { documentId })
  pedir(medica, 'linhaDoTempo', filho)
  pedir(medica, 'pessoas', filho)
  pedir(medica, 'conferirTambem', { documentId: IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro })
  pedir(medica, 'serie', { ...filho, exameId: 'hemoglobina_glicada' })

  pedir(familia, 'sair')
  return gravadas
}

function pdfDoPasseio(): Uint8Array {
  return Buffer.from('%PDF-1.4\n% passeio ficticio\n%%EOF\n', 'latin1')
}

function montarMultipart(campos: Record<string, string>): { corpo: Uint8Array; tipo: string } {
  const fronteira = 'fronteira-do-passeio'
  const png = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0])
  const partes: Buffer[] = []
  for (const [nome, valor] of Object.entries(campos)) {
    partes.push(Buffer.from(`--${fronteira}\r\nContent-Disposition: form-data; name="${nome}"\r\n\r\n${valor}\r\n`, 'utf8'))
  }
  for (const nome of ['certidao', 'documentoResponsavel']) {
    partes.push(Buffer.from(`--${fronteira}\r\nContent-Disposition: form-data; name="${nome}"; filename="${nome}.png"\r\nContent-Type: image/png\r\n\r\n`, 'utf8'))
    partes.push(png, Buffer.from('\r\n'))
  }
  partes.push(Buffer.from(`--${fronteira}--\r\n`))
  return { corpo: Buffer.concat(partes), tipo: `multipart/form-data; boundary=${fronteira}` }
}

function conferir(gravada: Gravada): void {
  const { nome, status, resposta } = gravada
  const previstas: Readonly<Record<number, unknown>> = ROTAS[nome].respostas
  expect(Object.hasOwn(previstas, status), `${nome} deu ${status}: ${resposta.texto.slice(0, 200)}`).toBe(true)
  const esperado = previstas[status]
  if (esperado === null) {
    expect(resposta.bytes.length, `${nome} ${status} sem corpo`).toBe(0)
  } else if (esperado === 'png') {
    expect(resposta.cabecalhos['content-type']).toBe('image/png')
    expect([...resposta.bytes.subarray(0, 4)]).toEqual(PNG)
  } else if (esperado === 'pdf') {
    expect(resposta.cabecalhos['content-type']).toBe('application/pdf')
    expect(Buffer.from(resposta.bytes.subarray(0, 5)).toString('latin1')).toBe('%PDF-')
  } else {
    expect(resposta.cabecalhos['content-type']).toBe('application/json; charset=utf-8')
    const bruto: unknown = resposta.json()
    const validado = v.safeParse(esperado as v.GenericSchema, bruto)
    expect(validado.success, `${nome} ${status}: ${JSON.stringify(validado.issues?.slice(0, 3).map((p) => [v.getDotPath(p), p.message]))}`).toBe(true)
    expect(chavesDesconhecidas(bruto, validado.output), `${nome} ${status}`).toEqual([])
  }
}

/** Diferenças de chaves entre duas respostas (listas comparadas pelo primeiro item, quando as duas têm itens). */
function diferencasDeForma(a: unknown, b: unknown, caminho = ''): string[] {
  if (Array.isArray(a) && Array.isArray(b)) return a.length && b.length ? diferencasDeForma(a[0], b[0], `${caminho}[]`) : []
  const objeto = (x: unknown): x is Record<string, unknown> => typeof x === 'object' && x !== null && !Array.isArray(x)
  if (!objeto(a) || !objeto(b)) return []
  const diferencas: string[] = []
  for (const chave of new Set([...Object.keys(a), ...Object.keys(b)])) {
    const aqui = caminho ? `${caminho}.${chave}` : chave
    if (!(chave in a)) diferencas.push(`falta no duplo: ${aqui}`)
    else if (!(chave in b)) diferencas.push(`sobra no duplo: ${aqui}`)
    else diferencas.push(...diferencasDeForma(a[chave], b[chave], aqui))
  }
  return diferencas
}

const PASTA_DE_EXEMPLOS = join(fileURLToPath(new URL('.', import.meta.url)), '..', 'contrato', 'exemplos')

/** Os campos que o back da dev (d4f1cdb) passou a mandar, e os que só o corrigido manda (LACUNA), por resposta. */
const CAMPOS = {
  documento: {
    daDev: ['origem', 'podeConferir', 'podeAbrir', 'podeBaixar', 'podeDescartar', 'enviadoPorVoce'],
    lacunas: ['podeConferirTambem', 'conferencias', 'childId', 'podeMudarDepoisDaFamilia'],
  },
  registro: {
    daDev: ['origem', 'laboratorio', 'dataColeta', 'podeConferir', 'recusa'],
    lacunas: ['statusDoDocumento', 'itensAConferir', 'podeAbrir', 'podeBaixar', 'dataDoDocumento', 'enviadoPorVoce', 'podeConferirTambem', 'conferencias', 'miniatura'],
  },
  exame: { daDev: ['coletas', 'casasDecimais', 'pontos'], lacunas: [] },
  crianca: { daDev: ['dataNascimento'], lacunas: ['laudosAConferir'] },
  leitura: { daDev: [], lacunas: ['fatorDoPapel', 'casasDecimais'] },
  ponto: { daDev: ['enviadoPor'], lacunas: ['origem', 'podeAbrir', 'podeBaixar', 'conferencias'] },
  aviso: { daDev: [], lacunas: ['cienteEm'] },
} as const

const MODOS: { nome: string; lacunas: boolean; back: BackVivo }[] = [
  { nome: 'corrigido (lacunas)', lacunas: true, back: 'dev' },
  { nome: 'back da dev', lacunas: false, back: 'dev' },
  { nome: 'back da demonstração', lacunas: false, back: 'demonstracao' },
]

describe.each(MODOS)('rotas do contrato: $nome', ({ lacunas, back }) => {
  const gravadas = passear(lacunas, back)
  const daDev = lacunas || back === 'dev'
  const existe = (nome: NomeDaRota) => (lacunas || !('lacuna' in ROTAS[nome])) && (daDev || !('soNaDev' in ROTAS[nome]))

  it('cada rota responde com sucesso no formato do contrato, sem chave desconhecida', () => {
    for (const gravada of gravadas) {
      if (!existe(gravada.nome)) continue
      conferir(gravada)
    }
    const vistas = new Set(gravadas.map((g) => `${g.nome} ${g.status}`))
    for (const nome of Object.keys(ROTAS) as NomeDaRota[]) {
      if (!existe(nome)) continue
      for (const status of Object.keys(ROTAS[nome].respostas)) expect(vistas, `${nome} ${status} não foi visto`).toContain(`${nome} ${status}`)
    }
  })

  it('rota que este back não tem dá o 404 do roteamento; cada campo sai só no back que o manda', () => {
    for (const g of gravadas) {
      if (existe(g.nome)) continue
      expect([g.nome, g.status, g.resposta.json().title]).toEqual([g.nome, 404, 'Not Found'])
    }
    const das = (nome: NomeDaRota) => gravadas.filter((g) => g.nome === nome)
    const respostas = {
      documento: das('documento')[0]?.resposta.json(),
      registro: das('linhaDoTempo')[0]?.resposta.json().items[0],
      exame: das('exames')[0]?.resposta.json().items[0],
      crianca: das('minhasCriancas')[0]?.resposta.json().items[0],
      leitura: das('leituras')[0]?.resposta.json().paginas[0].itens[0],
      ponto: das('serie')[0]?.resposta.json().pontos[0],
      aviso: das('visaoDaEscola')[0]?.resposta.json().alertas[0],
    }
    for (const [onde, campos] of Object.entries(CAMPOS) as [keyof typeof CAMPOS, (typeof CAMPOS)[keyof typeof CAMPOS]][]) {
      const resposta: Record<string, unknown> = respostas[onde]
      for (const chave of campos.daDev) expect(chave in resposta, `${onde}.${chave}`).toBe(daDev)
      for (const chave of campos.lacunas) expect(chave in resposta, `${onde}.${chave}`).toBe(lacunas)
    }
  })

  if (!lacunas && back === 'dev') {
    it('a forma de cada resposta é a mesma das respostas reais do back (contrato/exemplos)', () => {
      const exemplos = readdirSync(PASTA_DE_EXEMPLOS).filter((nome) => nome.endsWith('.json'))
      expect(exemplos.length).toBeGreaterThan(0)
      for (const arquivo of exemplos) {
        const [nome, status] = arquivo.split('.')
        const nossa = gravadas.find((g) => g.nome === nome && String(g.status) === status)
        expect(nossa, `o passeio não gerou ${arquivo}`).toBeDefined()
        if (!nossa) continue
        const real: unknown = JSON.parse(readFileSync(join(PASTA_DE_EXEMPLOS, arquivo), 'utf8'))
        expect(diferencasDeForma(nossa.resposta.json(), real), arquivo).toEqual([])
      }
    })
  }
})
