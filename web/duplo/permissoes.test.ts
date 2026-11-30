// A matriz de permissões de ponta a ponta, como o MatrixEndToEndTests do back: cada perfil chama cada rota de criança
// na mesma criança. "Não" tem de dar o mesmo 404 de recurso que não existe; as outras células passam pelo filtro
// (o que a rota faz depois não importa aqui; o gancho aoFiltrar faz o papel do registro de acessos do back).
import { describe, expect, it } from 'vitest'
import { ROTAS, montar, type NomeDaRota } from '../contrato/rotas.ts'
import { MATRIZ, PERFIS_DA_MATRIZ } from './acesso.ts'
import { CRIANCA, PESSOAS, type ChaveDaPessoa } from './cenarios.ts'
import { IDS_DO_ESTADO_BASE } from './estado-inicial.ts'
import { DEFINICOES } from './nucleo.ts'
import { entrar, novoDuplo, pdfFicticio, semTraceId, type Cliente, type Resposta } from './teste-apoio.ts'

/** A matriz digitada de novo a partir de Access/Policy/PermissionMatrix.cs, para conferir a cópia do duplo. */
const DO_BACK = {
  ResumoECartao: 'S S S S S N',
  CurvasDeExame: 'S S N N S N',
  ResumoDosRelatorios: 'S S P P P P',
  CopiaLimpa: 'S L P N P P',
  EnviarDocumento: 'S S S N S N',
  ConfirmarLeitura: 'P P P N P P',
  EscreverAlerta: 'S S S S N N',
  LerAlertas: 'S P P P S N',
  ConcederERevogar: 'S N N N N N',
  Baixar: 'S P P N N P',
  RegistroDeAcessos: 'S P P P N N',
  VisaoDaEscola: 'S N N S N N',
  EscreverObservacao: 'N N N S N N',
  EditarSobreACrianca: 'S N N N N N',
  DescartarDocumento: 'S P P N P P',
} as const

const LETRA = { nao: 'N', sim: 'S', so_proprios: 'P', proprio_ou_liberado: 'L' } as const

const ROTAS_DE_CRIANCA = (Object.keys(ROTAS) as NomeDaRota[]).filter((nome) => 'deCrianca' in ROTAS[nome])
const PERFIS: ChaveDaPessoa[] = ['familia', 'medica', 'profissional', 'escola', 'visitante', 'revogado']
const NAO_EXISTE = '01926a00-0000-7000-8000-00000000dead'

/** Corpo plausível de cada rota, para o model binding não barrar antes do filtro. */
const CORPOS: Partial<Record<NomeDaRota, unknown>> = {
  gravarSobre: { conteudo: 'Texto novo do cartão.' },
  decidir: { decisao: 'nao_e_exame' },
  confirmarPagina: {},
  confirmarLaudo: {},
  registrarManual: { data: '2024-01-01', tipo: 'Receita' },
  escreverObservacao: { tema: 'rotina', texto: 'Observação de teste.' },
}

function pedirRota(cliente: Cliente, nome: NomeDaRota, ids: Record<string, string>): Resposta {
  const rota = ROTAS[nome]
  const caminho = montar(rota.caminho, { n: 1, exameId: 'glicose_jejum', ...ids })
  if (nome === 'enviarDocumento') return cliente.pedir('POST', caminho, { corpo: pdfFicticio(), cabecalhos: { 'content-type': 'application/pdf' } })
  return cliente.pedir(rota.metodo, caminho, { corpo: CORPOS[nome] })
}

function idsReais(cliente: Cliente): Record<string, string> {
  const leituras = cliente.get(`/documents/${IDS_DO_ESTADO_BASE.documentoAntigoDeAbril}/readings`).json()
  return {
    childId: CRIANCA.childId,
    documentId: IDS_DO_ESTADO_BASE.documentoAntigoDeAbril,
    readingId: leituras.paginas[0].itens[0].readingId,
    alertId: IDS_DO_ESTADO_BASE.alerta,
  }
}

describe('matriz de permissões', () => {
  it('é a mesma do back, célula a célula', () => {
    for (const [acao, linha] of Object.entries(DO_BACK)) {
      expect(MATRIZ[acao as keyof typeof MATRIZ].map((p) => LETRA[p]).join(' '), acao).toBe(linha)
    }
    expect(PERFIS_DA_MATRIZ).toEqual(['responsavel', 'profissional_tudo', 'profissional_essencial', 'escola', 'visitante', 'revogado'])
  })

  it('toda rota de criança do contrato passa pelo filtro, e só elas', () => {
    for (const nome of Object.keys(ROTAS) as NomeDaRota[]) {
      expect(DEFINICOES[nome].acao !== undefined, nome).toBe('deCrianca' in ROTAS[nome])
    }
  })

  for (const chave of PERFIS) {
    const pessoa = PESSOAS[chave]
    const perfil = pessoa.perfil
    if (perfil === null) throw new Error(`pessoa sem perfil na lista: ${chave}`)
    it(`${chave} (${pessoa.perfil}): "não" é 404 igual ao de recurso inexistente; o resto passa pelo filtro`, () => {
      const inexistente = semTraceId(entrar(novoDuplo().nucleo, 'familia').get(`/documents/${NAO_EXISTE}`))
      expect(inexistente).toEqual({ type: 'https://sanduleak.local/erros/nao_encontrado', title: 'Não encontrado.', status: 404 })

      for (const nome of ROTAS_DE_CRIANCA) {
        const filtro: { permitido: boolean; perfil: string | null }[] = []
        const duplo = novoDuplo({ aoFiltrar: (r) => filtro.push(r) })
        // Os ids das leituras nascem em cada instância: busca na mesma, antes de ligar o gancho de verdade.
        const ids = idsReais(entrar(duplo.nucleo, 'familia'))
        filtro.length = 0
        const cliente = entrar(duplo.nucleo, chave)
        const resposta = pedirRota(cliente, nome, ids)
        const acao = DEFINICOES[nome].acao
        if (!acao) throw new Error(`rota sem ação: ${nome}`)
        const indice = PERFIS_DA_MATRIZ.indexOf(perfil)
        const esperado = MATRIZ[acao][indice] !== 'nao'

        expect(filtro, `${chave} ${nome}`).toHaveLength(1)
        expect(filtro[0]?.permitido, `${chave} ${nome} (${acao})`).toBe(esperado)
        expect(filtro[0]?.perfil).toBe(pessoa.perfil)
        if (!esperado) {
          expect(resposta.status, `${chave} ${nome}`).toBe(404)
          expect(semTraceId(resposta)).toEqual(inexistente)
          expect(resposta.cabecalhos['content-type']).toBe('application/problem+json')
        } else {
          expect([401, 405, 415, 429], `${chave} ${nome}`).not.toContain(resposta.status)
        }

        // O mesmo pedido com o recurso de outra criança (que não existe) dá o mesmo 404, para qualquer perfil.
        const idsFalsos = Object.fromEntries(Object.keys(ids).map((k) => [k, NAO_EXISTE]))
        const falso = pedirRota(cliente, nome, idsFalsos)
        expect(falso.status, `${chave} ${nome} inexistente`).toBe(404)
        expect(semTraceId(falso)).toEqual(inexistente)
      }
    })
  }

  it('escola nunca recebe exame: nem curva, nem leituras, nem documento da família, nem registro alheio', () => {
    const escola = entrar(novoDuplo().nucleo, 'escola')
    const filho = CRIANCA.childId
    const documento = IDS_DO_ESTADO_BASE.documentoAntigoDeAbril
    expect(escola.get(`/children/${filho}/exams`).status).toBe(404)
    expect(escola.get(`/children/${filho}/exams/glicose_jejum/series`).status).toBe(404)
    expect(escola.get(`/documents/${documento}/readings`).status).toBe(404)
    expect(escola.get(`/documents/${documento}`).status).toBe(404)
    expect(escola.get(`/children/${filho}/timeline`).json().items).toEqual([])
    const visao = escola.get(`/children/${filho}/school`).json()
    expect(Object.keys(visao)).toEqual(['sobre', 'alertas', 'observacoes'])
    expect(visao.observacoes).toHaveLength(5)
  })

  it('profissional essencial vê só o que enviou; médica (tudo) vê o documento da família mas não confere', () => {
    const hoje = novoDuplo({ lacunas: false })
    const documento = IDS_DO_ESTADO_BASE.documentoAntigoDeAbril
    expect(entrar(hoje.nucleo, 'profissional').get(`/documents/${documento}`).status).toBe(404)
    const medicaHoje = entrar(hoje.nucleo, 'medica')
    // Back da dev (PaginaDoDocumento.cs:63-64): a página do laudo da família é servida ao nível tudo, mas o
    // `podeAbrir` do documento diz que não (o adaptador do front corrige). O de outubro ela ainda não validou.
    const outubro = IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro
    expect(medicaHoje.get(`/documents/${outubro}`).json()).toMatchObject({ status: 'conferido', podeAbrir: false, podeConferir: false, origem: 'familia' })
    expect(medicaHoje.get(`/documents/${outubro}/pages/1`).status).toBe(200)
    // O de abril ela validou: pela regra, "pode conferir" e abre, mesmo conferido.
    expect(medicaHoje.get(`/documents/${documento}`).json()).toMatchObject({ podeAbrir: true, podeConferir: true })
    expect(medicaHoje.get(`/children/${CRIANCA.childId}/exams`).json().items.length).toBeGreaterThan(0)
    // Back da demonstração: a regra de antes, só o que ela enviou.
    const demonstracao = entrar(novoDuplo({ lacunas: false, back: 'demonstracao' }).nucleo, 'medica')
    expect(demonstracao.get(`/documents/${documento}/pages/1`).status).toBe(404)

    // Back corrigido: a médica que confere o laudo da família vê a página (e ainda não baixa).
    const medica = entrar(novoDuplo().nucleo, 'medica')
    const visto = medica.get(`/documents/${documento}`).json()
    expect(visto).toMatchObject({ status: 'conferido', podeConferir: false, podeAbrir: true, podeBaixar: false, origem: 'familia' })
    expect(medica.get(`/documents/${documento}/pages/1`).status).toBe(200)
  })
})
