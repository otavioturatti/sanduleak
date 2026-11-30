// Os dados de ponta a ponta, sem tela: navegador, proxy do Vite e servidor falso. A médica entra pelo caminho do back
// e cada rota principal responde no formato do contrato. Não carrega o aplicativo (as telas têm os próprios roteiros):
// as chamadas saem de uma página da mesma origem, como sairiam das telas.
import type { Page } from '@playwright/test'
import { ENDERECO_DO_DUPLO, criarLaudo, reiniciar } from './apoio/duplo.ts'
import { CRIANCA, IDS_DO_ESTADO_BASE, PESSOAS, entrarComo, entrarPeloLink } from './apoio/entrar.ts'
import { expect, test } from './apoio/teste.ts'

const backReal = process.env.E2E_BACK_REAL === '1'

test.beforeEach(() => {
  test.skip(backReal, 'Usa as contas e as rotas de controle do servidor falso')
})

/** Pede uma rota de dentro da página e devolve o status e o corpo (JSON, quando há). */
async function pedir(page: Page, caminho: string, metodo = 'GET'): Promise<{ status: number; corpo: unknown }> {
  return page.evaluate(
    async ({ caminho, metodo }) => {
      const r = await fetch(`/api/v1${caminho}`, { method: metodo })
      const texto = await r.text()
      return { status: r.status, corpo: texto === '' ? null : (JSON.parse(texto) as unknown) }
    },
    { caminho, metodo },
  )
}

test('a médica entra pelo link e as rotas principais respondem', async ({ page }) => {
  await reiniciar()
  await entrarPeloLink(page, 'medica')
  const filho = CRIANCA.childId
  const outubro = IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro

  expect(await pedir(page, '/me')).toEqual({
    status: 200,
    corpo: { userId: PESSOAS.medica.userId, tipoDeConta: 'profissional', nome: 'Dra. Iolanda Ferraz Quintal', verificado: true },
  })
  const criancas = await pedir(page, '/me/children')
  expect(criancas.status).toBe(200)
  const lista = (criancas.corpo as { items: { nome: string; laudosAConferir: number }[] }).items
  expect(lista).toHaveLength(8)
  expect(lista.filter((c) => c.laudosAConferir > 0).map((c) => c.nome)).toEqual(['Benício Pedrassi Ervedal', 'Leocádia Morvante Isquel'])

  for (const caminho of [
    `/children/${filho}/timeline`,
    `/children/${filho}/people`,
    `/children/${filho}/about`,
    `/children/${filho}/exams`,
    `/children/${filho}/exams/hemoglobina_glicada/series`,
    `/children/${filho}/alerts`,
    `/documents/${outubro}`,
    `/documents/${outubro}/readings`,
  ]) {
    expect((await pedir(page, caminho)).status, caminho).toBe(200)
  }
  // A médica não é escola nem família: a rota da escola responde como recurso que não existe.
  expect((await pedir(page, `/children/${filho}/school`)).status).toBe(404)

  const linha = (await pedir(page, `/children/${filho}/timeline`)).corpo as { items: { documentId: string; podeConferirTambem: boolean }[] }
  expect(linha.items.find((r) => r.documentId === outubro)?.podeConferirTambem).toBe(true)
  const pagina = await page.evaluate(async (id) => {
    const r = await fetch(`/api/v1/documents/${id}/pages/1`)
    return [r.status, r.headers.get('content-type')]
  }, outubro)
  expect(pagina).toEqual([200, 'image/png'])
  expect((await pedir(page, `/documents/${outubro}/validate`, 'POST')).status).toBe(204)
})

test('o atalho de desenvolvimento abre a sessão da escola e leva ao destino', async ({ page }) => {
  await reiniciar()
  await entrarComo(page, 'escola', '/__duplo/pessoas')
  expect(new URL(page.url()).pathname).toBe('/__duplo/pessoas')
  expect((await pedir(page, '/me')).corpo).toMatchObject({ tipoDeConta: 'escola', nome: 'Escola Girassol de Exemplo' })
  const visao = (await pedir(page, `/children/${CRIANCA.childId}/school`)).corpo as { alertas: { origem: string; cienteEm: string | null }[] }
  expect(visao.alertas.map((a) => [a.origem, a.cienteEm === null])).toEqual([
    ['familia', true],
    ['profissional', false],
  ])
})

/** Reinicia o duplo imitando um back vivo (duplo/LEIA.md: modos dev e demonstração). */
async function reiniciarComo(back: 'dev' | 'demonstracao'): Promise<void> {
  const resposta = await fetch(`${ENDERECO_DO_DUPLO}/__duplo/reiniciar`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ lacunas: false, back }),
  })
  expect(resposta.status).toBe(204)
}

/** Decide um item pela página, como a tela faria (POST com corpo JSON, mesma origem). */
async function decidir(page: Page, readingId: string, corpo: Record<string, unknown>): Promise<number> {
  return page.evaluate(
    async ({ readingId, corpo }) =>
      (
        await fetch(`/api/v1/readings/${readingId}/decision`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(corpo),
        })
      ).status,
    { readingId, corpo },
  )
}

interface ItemLido {
  readingId: string
  situacao: string
  unidadePadrao: string | null
}

async function itemBarrado(page: Page, documentId: string): Promise<ItemLido | undefined> {
  const leituras = (await pedir(page, `/documents/${documentId}/readings`)).corpo as { paginas: { itens: ItemLido[] }[] }
  return leituras.paginas.flatMap((p) => p.itens).find((i) => i.situacao === 'confirmar')
}

test('back da dev (d4f1cdb): as rotas e os campos novos, e a correção pede a unidade', async ({ page }) => {
  await reiniciarComo('dev')
  try {
    const { documentId } = await criarLaudo({ cenario: 'barrado', pessoa: 'familia' })
    await entrarComo(page, 'familia', '/__duplo/pessoas')
    expect((await pedir(page, '/me')).status).toBe(200)
    expect((await pedir(page, `/children/${CRIANCA.childId}/people`)).status).toBe(404)
    const documento = (await pedir(page, `/documents/${documentId}`)).corpo as Record<string, unknown>
    expect(documento).toMatchObject({ origem: 'familia', podeConferir: true, enviadoPorVoce: true })
    expect('podeConferirTambem' in documento).toBe(false)
    const barrado = await itemBarrado(page, documentId)
    expect(barrado?.unidadePadrao).toBeNull()
    expect(await decidir(page, barrado?.readingId ?? '', { decisao: 'corrigido', valorCorrigido: 5.1 })).toBe(400)
    expect(await decidir(page, barrado?.readingId ?? '', { decisao: 'corrigido', valorCorrigido: 5.1, unidadeCorrigida: '%' })).toBe(204)
    // A unidade que o front busca quando o item vem sem ela: a da série do exame, mesmo sem ponto.
    expect((await pedir(page, `/children/${CRIANCA.childId}/exams/ferritina/series`)).corpo).toMatchObject({ unidade: 'ng/mL', pontos: [] })
  } finally {
    await reiniciar()
  }
})

test('back da demonstração: sem as rotas de d4f1cdb; a unidade vem no item e a correção passa sem ela', async ({ page }) => {
  await reiniciarComo('demonstracao')
  try {
    const { documentId } = await criarLaudo({ cenario: 'barrado', pessoa: 'familia' })
    await entrarComo(page, 'familia', '/__duplo/pessoas')
    expect((await pedir(page, '/me')).status).toBe(404)
    expect((await pedir(page, `/children/${CRIANCA.childId}/exams/series`)).status).toBe(404)
    expect('origem' in ((await pedir(page, `/documents/${documentId}`)).corpo as Record<string, unknown>)).toBe(false)
    const barrado = await itemBarrado(page, documentId)
    expect(barrado?.unidadePadrao).toBe('%')
    expect(await decidir(page, barrado?.readingId ?? '', { decisao: 'corrigido', valorCorrigido: 5.1 })).toBe(204)
  } finally {
    await reiniciar()
  }
})

test('a cena do vídeo sobe pronta para a família conferir', async ({ page }) => {
  await reiniciar()
  const { documentId, childId } = await criarLaudo({ cenario: 'cena', pessoa: 'familia' })
  await entrarComo(page, 'familia', '/__duplo/pessoas')
  const leituras = (await pedir(page, `/documents/${documentId}/readings`)).corpo as {
    paginas: { itens: { situacao: string; impresso: { exame: string } }[] }[]
  }
  expect(leituras.paginas.map((p) => p.itens.length)).toEqual([17, 6])
  expect(leituras.paginas.flatMap((p) => p.itens).filter((i) => i.situacao === 'confirmar').map((i) => i.impresso.exame)).toEqual([
    'HEMOGLOBINA GLICADA (HbA1c)',
    'GAMA GT',
  ])
  expect(childId).toBe(CRIANCA.childId)
})
