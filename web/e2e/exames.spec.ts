// Exames, de ponta a ponta, contra o servidor falso (maquetes/40-exames.html). Roda no computador (1440 x 900) e no
// telefone (390 x 844): a médica abre a lista com os gráficos pequenos, abre a hemoglobina glicada, abre um ponto e
// vai ao laudo; baixa com o código do dia certo e errado; a escola nunca vê Exames; e o 5,1 de 19/03/2024 entra no
// gráfico depois de o laudo da cena ser confirmado. Com CAPTURAS_DE_EXAMES=<pasta>, tira uma captura de cada estado.
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import type { Locator, Page, Request, TestInfo } from '@playwright/test'
import { PREFIXO_DE_ERRO } from '../contrato/codigos.ts'
import { criarLaudo, reiniciar } from './apoio/duplo.ts'
import { CRIANCA, IDS_DO_ESTADO_BASE, codigoDoSms, entrarComo } from './apoio/entrar.ts'
import { expect, test } from './apoio/teste.ts'

const backReal = process.env.E2E_BACK_REAL === '1'
const CAPTURAS = process.env.CAPTURAS_DE_EXAMES
const FILHO = CRIANCA.childId
const LISTA = `/c/${FILHO}/exames`
const HBA1C = `${LISTA}/hemoglobina_glicada`
/** A série da hemoglobina glicada (uma por exame; a de várias de uma vez é outra rota). */
const SERIE_DA_HBA1C = /\/api\/v1\/children\/[^/]+\/exams\/hemoglobina_glicada\/series(\?|$)/
const ROTA_DA_LISTA = /\/api\/v1\/children\/[^/]+\/exams$/

/** As cores dos tokens (src/estilo/gerado/tokens.css), como o navegador as devolve. */
const FORTE = 'rgb(20, 122, 110)'
const BRANCO = 'rgb(255, 255, 255)'

type Item = Record<string, unknown>

/** Troca os pontos da série da hemoglobina glicada antes de chegarem à tela: os casos que o acervo não tem. */
async function trocarPontos(page: Page, trocar: (pontos: Item[]) => Item[]): Promise<void> {
  await page.route(SERIE_DA_HBA1C, async (rota) => {
    const resposta = await rota.fetch()
    const corpo = (await resposta.json()) as Item & { pontos: Item[] }
    await rota.fulfill({ response: resposta, json: { ...corpo, pontos: trocar(corpo.pontos) } })
  })
}

/** Uma propriedade do estilo calculado de um elemento (ou do pseudo-elemento dele). */
function estilo(alvo: Locator, propriedade: string, pseudo: string | null = null): Promise<string> {
  return alvo.evaluate((no, [p, ps]) => getComputedStyle(no, ps).getPropertyValue(p), [propriedade, pseudo] as const)
}

/** O botão do ponto de uma data no gráfico aberto. */
function pontoDe(page: Page, data: string): Locator {
  return page
    .getByRole('group', { name: /^Gráfico de hemoglobina glicada/ })
    .getByRole('button', { name: new RegExp(`coleta em ${data.replace(/\//g, '\\/')}`) })
}

test.beforeEach(async () => {
  test.skip(backReal, 'Usa as contas, os laudos prontos e as rotas de controle do servidor falso')
  await reiniciar()
})

function noTelefone(info: TestInfo): boolean {
  return info.project.name === 'telefone'
}

/** Os pedidos de Exames que a página fez: a lista é uma leitura só, e nunca uma por exame. */
function contarPedidos(page: Page): { exames: string[]; series: string[] } {
  const vistos = { exames: [] as string[], series: [] as string[] }
  // Conta o pedido que terminou: no desenvolvimento o modo estrito do React desmonta e monta a tela uma vez, e o
  // primeiro pedido é cancelado antes da resposta.
  page.on('requestfinished', (pedido: Request) => {
    const url = new URL(pedido.url())
    if (!url.pathname.startsWith('/api/')) return
    if (/\/exams$/.test(url.pathname)) vistos.exames.push(url.pathname)
    if (/\/series$/.test(url.pathname)) vistos.series.push(url.pathname)
  })
  return vistos
}

/** Nenhuma palavra que interprete valor de exame (regra de produto e de vigilância sanitária). */
async function semInterpretarValor(page: Page): Promise<void> {
  const texto = await page.locator('main').innerText()
  expect(texto).not.toMatch(/\b(alto|alta|baixo|baixa|alterado|alterada|normal|anormal|elevado|elevada)\b/i)
}

async function semRolagemDeLado(page: Page): Promise<void> {
  const [largura, visivel] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth])
  expect(largura).toBeLessThanOrEqual(visivel)
}

/** Um problema do back, como o servidor falso responde (problem+json com o código no `type`). */
function problema(status: number, codigo: string | null) {
  return {
    status,
    contentType: 'application/problem+json',
    body: JSON.stringify(codigo ? { type: PREFIXO_DE_ERRO + codigo, title: codigo, status } : { title: 'Too Many Requests', status }),
  }
}

async function capturar(page: Page, info: TestInfo, nome: string): Promise<void> {
  if (!CAPTURAS) return
  mkdirSync(CAPTURAS, { recursive: true })
  // As letras carregadas e tudo parado (o fio inteiro, sem animação), como as capturas das maquetes.
  await page.evaluate(async () => {
    document.documentElement.classList.add('parado')
    await document.fonts.ready
  })
  await page.waitForTimeout(300)
  await page.screenshot({ path: join(CAPTURAS, `${nome}-${noTelefone(info) ? 't' : 'c'}.png`) })
}

/** Abre a tela já parada (?parado=1: o fio inteiro, sem animação), como as capturas das maquetes. */
async function abrir(page: Page, pessoa: 'medica' | 'familia' | 'escola', caminho: string): Promise<void> {
  await entrarComo(page, pessoa, `${caminho}?parado=1`)
}

test('a médica vê todos os exames de uma vez, com os gráficos pequenos, numa leitura só', async ({ page, semProblemaDeAcessibilidade }, info) => {
  const pedidos = contarPedidos(page)
  await abrir(page, 'medica', LISTA)
  const telefone = noTelefone(info)

  await expect(page.getByRole('heading', { level: 2, name: telefone ? 'Exames' : 'Exames com mais de um valor' })).toBeVisible()
  const graficos = page.getByRole('img', { name: /^Gráfico de / })
  await expect(graficos).toHaveCount(4)
  await expect(page.getByRole('img', { name: 'Gráfico de hemoglobina glicada (HbA1c), em %: 5,2 em 11/04/2023, 5,0 em 17/10/2023, 5,4 em 12/08/2024' })).toBeVisible()
  for (const nome of ['Colesterol total', 'Glicose de jejum', 'Hemoglobina', 'Hemoglobina glicada (HbA1c)']) {
    await expect(page.getByRole('link', { name: nome, exact: true })).toBeVisible()
  }
  if (telefone) {
    await expect(page.getByText('10 com um valor só')).toBeVisible()
    await page.getByRole('button', { name: 'Ver os 10 exames com um valor só' }).click()
    await expect(page.getByRole('link', { name: 'Plaquetas' })).toBeVisible()
  } else {
    await expect(page.getByRole('heading', { level: 2, name: 'Com um valor só' })).toBeVisible()
    await expect(page.getByRole('link', { name: 'Plaquetas' })).toBeVisible()
  }
  await semInterpretarValor(page)
  await semRolagemDeLado(page)
  await semProblemaDeAcessibilidade()
  expect(pedidos.exames).toHaveLength(1)
  expect(pedidos.series).toHaveLength(0)
  if (telefone) await page.getByRole('button', { name: /exames com um valor só/ }).click()
  await capturar(page, info, 'lista')
})

test('abre a hemoglobina glicada, abre um ponto e vai ao laudo', async ({ page, semProblemaDeAcessibilidade }, info) => {
  const telefone = noTelefone(info)
  await abrir(page, 'medica', LISTA)
  await page.getByRole('link', { name: 'Hemoglobina glicada (HbA1c)', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`${HBA1C}$`))

  await expect(page.getByRole('heading', { level: 2, name: 'Hemoglobina glicada (HbA1c)' })).toBeVisible()
  await expect(page.getByText(telefone ? /\(3,75 a 6,75 %\)/ : /de 3,75 a 6,75 %/)).toBeVisible()
  const grafico = page.getByRole('group', { name: 'Gráfico de hemoglobina glicada (HbA1c), em %. Os mesmos valores estão na tabela.' })
  await expect(grafico).toBeVisible()
  await expect(grafico.getByRole('button')).toHaveCount(3)
  // As duas referências impressas aparecem como texto, cada uma como o laudo imprimiu.
  await expect(page.getByText('4,0 a 5,6 %').first()).toBeVisible()
  await expect(page.getByText('4,0 - 5,6').first()).toBeAttached()
  await semInterpretarValor(page)
  await semRolagemDeLado(page)
  await semProblemaDeAcessibilidade()
  await capturar(page, info, 'curva')

  const ponto = grafico.getByRole('button', { name: /^5,4 %, coleta em 12\/08\/2024, Lumeral, enviado por você/ })
  await ponto.click()
  const valor = page.getByRole('dialog', { name: '12/08/2024' })
  await expect(valor).toBeVisible()
  await expect(valor.getByText('Lumeral Medicina Diagnóstica')).toBeVisible()
  await expect(valor.getByText('Referência impressa neste laudo: 4,0 - 5,6')).toBeVisible()
  await expect(valor.getByText('Enviado por você.')).toBeVisible()
  await expect(valor.getByRole('button', { name: 'Baixar o laudo' })).toBeVisible()
  await semProblemaDeAcessibilidade()
  await capturar(page, info, 'ponto')

  await valor.getByRole('link', { name: 'Ver o laudo' }).click()
  await expect(page).toHaveURL(new RegExp(`/c/${FILHO}/registro/${IDS_DO_ESTADO_BASE.documentoDaLumeral}$`))
})

test('o caminho de volta do gráfico é um botão à vista, antes do nome do exame e alinhado com ele', async ({ page }) => {
  await abrir(page, 'medica', HBA1C)
  const voltar = page.getByRole('link', { name: 'Voltar para todos os exames' })
  const titulo = page.getByRole('heading', { level: 2, name: 'Hemoglobina glicada (HbA1c)' })
  await expect(voltar).toBeVisible()
  const [caixaDoVoltar, caixaDoTitulo] = [await voltar.boundingBox(), await titulo.boundingBox()]
  if (!caixaDoVoltar || !caixaDoTitulo) throw new Error('O cabeçalho do gráfico não apareceu')
  expect(caixaDoVoltar.y + caixaDoVoltar.height).toBeLessThanOrEqual(caixaDoTitulo.y)
  expect(Math.abs(caixaDoVoltar.x - caixaDoTitulo.x)).toBeLessThanOrEqual(1)
  // Um controle com borda e área de clique de botão, não um texto sublinhado.
  expect(caixaDoVoltar.height).toBeGreaterThanOrEqual(36)
  expect(await voltar.evaluate((no) => getComputedStyle(no).borderTopWidth)).toBe('1px')
  await voltar.click()
  await expect(page).toHaveURL(new RegExp(`${LISTA}$`))
})

/** As caixas do que está escrito no gráfico grande (valores, datas): para conferir que o resumo não cobre nada. */
async function caixasDosValores(page: Page, valores: readonly string[]) {
  const textos = page.locator('figure svg text')
  const caixas: { x: number; y: number; width: number; height: number }[] = []
  for (let i = 0; i < (await textos.count()); i++) {
    const texto = textos.nth(i)
    if (!valores.includes((await texto.textContent()) ?? '')) continue
    const caixa = await texto.boundingBox()
    if (caixa) caixas.push(caixa)
  }
  return caixas
}

function cruzam(a: { x: number; y: number; width: number; height: number }, b: { x: number; y: number; width: number; height: number }): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

test('passar o mouse num ponto mostra o resumo, sem cobrir os outros valores; o clique abre o valor inteiro', async ({ page }, info) => {
  test.skip(noTelefone(info), 'No toque não há resumo: o toque já abre a folha')
  await abrir(page, 'medica', HBA1C)
  const grafico = page.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ })
  const resumo = page.locator('[data-resumo-do-ponto]')
  const ponto = grafico.getByRole('button', { name: /coleta em 17\/10\/2023/ })

  await ponto.hover()
  await expect(resumo).toBeVisible()
  await expect(resumo).toContainText('17/10/2023')
  await expect(resumo).toContainText('5,0 %')
  await expect(resumo).toContainText('Laboratório Quelvara')
  await expect(resumo).toContainText('Clique para ver mais')
  await semInterpretarValor(page)
  const caixaDoResumo = await resumo.boundingBox()
  if (!caixaDoResumo) throw new Error('O resumo não apareceu')
  for (const caixa of await caixasDosValores(page, ['5,2', '5,4'])) expect(cruzam(caixaDoResumo, caixa)).toBe(false)
  for (const outro of [/coleta em 11\/04\/2023/, /coleta em 12\/08\/2024/]) {
    const circulo = await grafico.getByRole('button', { name: outro }).locator('circle').last().boundingBox()
    if (circulo) expect(cruzam(caixaDoResumo, circulo)).toBe(false)
  }

  // Sai de cima: o resumo some. O clique abre o balão, e o resumo não fica por cima dele.
  await page.mouse.move(1, 1)
  await expect(resumo).toHaveCount(0)
  await ponto.click()
  await expect(page.getByRole('dialog', { name: '17/10/2023' })).toBeVisible()
  await expect(resumo).toHaveCount(0)
  await page.keyboard.press('Escape')
  // O foco volta ao ponto que abriu (no quadro seguinte): só depois disso o teclado começa de outro ponto.
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(ponto).toBeFocused()

  // Pelo teclado, o mesmo resumo, dizendo como abrir.
  await grafico.getByRole('button', { name: /coleta em 11\/04\/2023/ }).focus()
  await page.keyboard.press('ArrowRight')
  await expect(ponto).toBeFocused()
  await expect(resumo).toContainText('Enter para ver mais')
})

test('nos gráficos pequenos da lista, passar o mouse num ponto mostra só a data e o valor', async ({ page }, info) => {
  test.skip(noTelefone(info), 'No toque não há resumo')
  await abrir(page, 'medica', LISTA)
  const linha = page.getByRole('listitem').filter({ has: page.getByRole('link', { name: 'Colesterol total', exact: true }) })
  const ponto = await linha.locator('svg circle').nth(1).boundingBox()
  if (!ponto) throw new Error('O gráfico pequeno não apareceu')
  await page.mouse.move(ponto.x + ponto.width / 2, ponto.y + ponto.height / 2)
  const resumo = page.locator('[data-resumo-do-ponto]')
  await expect(resumo).toBeVisible()
  await expect(resumo).toHaveText(/^17\/10\/2023\s*160 mg\/dL$/)
  // O ponto do resumo acende, como no gráfico aberto; os outros, não.
  await expect.poll(() => estilo(linha.locator('svg circle').nth(1), 'fill')).toBe(FORTE)
  expect(await estilo(linha.locator('svg circle').nth(0), 'fill')).not.toBe(FORTE)
  await page.mouse.move(1, 1)
  await expect(resumo).toHaveCount(0)
  await expect.poll(() => estilo(linha.locator('svg circle').nth(1), 'fill')).not.toBe(FORTE)
})

test('as linhas que abrem um gráfico respondem do mesmo jeito: a folha branca aparece atrás e o nome sublinha', async ({ page }, info) => {
  test.skip(noTelefone(info), 'Mouse: no computador')
  await abrir(page, 'medica', LISTA)
  for (const nome of ['Colesterol total', 'Plaquetas']) {
    const link = page.getByRole('link', { name: nome, exact: true })
    const linha = page.getByRole('listitem').filter({ has: link }).last()
    await expect.poll(() => estilo(linha, 'background-color', '::before')).toBe('rgba(0, 0, 0, 0)')
    await link.hover()
    await expect.poll(() => estilo(linha, 'background-color', '::before')).toBe(BRANCO)
    await expect.poll(() => estilo(link, 'text-decoration-line')).toBe('underline')
    await page.mouse.move(1, 1)
    await expect.poll(() => estilo(linha, 'background-color', '::before')).toBe('rgba(0, 0, 0, 0)')
  }
})

test('no telefone, tocar num ponto abre a folha, sem resumo', async ({ page }, info) => {
  test.skip(!noTelefone(info), 'Só no telefone')
  await abrir(page, 'familia', HBA1C)
  await page.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ }).getByRole('button', { name: /coleta em 17\/10\/2023/ }).tap()
  await expect(page.getByRole('dialog', { name: '17/10/2023' })).toBeVisible()
  await expect(page.locator('[data-resumo-do-ponto]')).toHaveCount(0)
})

test('o laudo da família: a médica vê e confere também, mas não baixa', async ({ page }, info) => {
  await abrir(page, 'medica', HBA1C)
  const grafico = page.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ })
  await grafico.getByRole('button', { name: /^5,0 %, coleta em 17\/10\/2023/ }).click()
  const valor = page.getByRole('dialog', { name: '17/10/2023' })
  await expect(valor.getByText('Enviado pela família, ainda sem conferência do médico. No laudo, você confere também.')).toBeVisible()
  await expect(valor.getByRole('button', { name: 'Baixar o laudo' })).toHaveCount(0)
  await capturar(page, info, 'ponto-familia')
  await valor.getByRole('link', { name: 'Ver o laudo' }).click()
  await expect(page).toHaveURL(new RegExp(`/c/${FILHO}/laudo/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}$`))
})

test('o ponto abre pelo teclado e Esc devolve o foco', async ({ page }, info) => {
  test.skip(noTelefone(info), 'Teclado: no computador')
  await abrir(page, 'medica', HBA1C)
  const grafico = page.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ })
  const primeiro = grafico.getByRole('button', { name: /^5,2 %/ })
  await primeiro.focus()
  await page.keyboard.press('ArrowRight')
  const segundo = grafico.getByRole('button', { name: /^5,0 %/ })
  await expect(segundo).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: '17/10/2023' })).toBeVisible()
  await expect(segundo).toHaveAttribute('aria-expanded', 'true')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(segundo).toBeFocused()
})

/** Abre o valor do laudo que quem usa pode baixar e toca em "Baixar o laudo". */
async function pedirParaBaixar(page: Page, info: TestInfo): Promise<{ data: string }> {
  // A médica baixa o laudo que ela enviou (12/08/2024); a mãe baixa qualquer laudo do filho (no telefone, o de 17/10/2023).
  const telefone = noTelefone(info)
  const data = telefone ? '17/10/2023' : '12/08/2024'
  const grafico = page.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ })
  await grafico.getByRole('button', { name: new RegExp(`coleta em ${data.replace(/\//g, '\\/')}`) }).click()
  await page.getByRole('dialog', { name: data }).getByRole('button', { name: 'Baixar o laudo' }).click()
  return { data }
}

test('baixa o laudo com o código do dia, depois de um código errado', async ({ page }, info) => {
  const telefone = noTelefone(info)
  await abrir(page, telefone ? 'familia' : 'medica', HBA1C)
  const desde = new Date(Date.now() - 1000)
  const { data } = await pedirParaBaixar(page, info)

  const baixar = page.getByRole('dialog', { name: `Baixar o laudo de ${data}` })
  await expect(baixar.getByText(/Mandamos agora um código de 6 números por SMS/)).toBeVisible()
  const campo = baixar.getByLabel('Código do SMS')
  await expect(campo).toBeFocused()
  await capturar(page, info, 'baixar')

  const certo = await codigoDoSms(telefone ? 'familia' : 'medica', desde)
  const errado = certo.slice(0, 5) + String((Number(certo[5]) + 1) % 10)
  await campo.fill(errado)
  await baixar.getByRole('button', { name: 'Confirmar e baixar' }).click()
  await expect(baixar.getByRole('alert')).toContainText('Este código não confere ou já venceu.')
  await expect(baixar.getByRole('alert')).toContainText('Depois de 5 erros')
  if (!telefone) await capturar(page, info, 'baixar-erro')

  await campo.fill(certo)
  const download = page.waitForEvent('download')
  await baixar.getByRole('button', { name: 'Confirmar e baixar' }).click()
  expect((await download).suggestedFilename()).toMatch(/^laudo-.*\.pdf$/)
  await expect(page.getByRole('status').filter({ hasText: 'Laudo baixado.' })).toBeVisible()
})

test('com os downloads parados, a tela diz a regra e deixa ver o laudo', async ({ page }, info) => {
  test.skip(noTelefone(info), 'O mesmo balão; no telefone a folha é a mesma do código')
  // O servidor falso não troca contato da conta: a resposta 423 vem pela rota do navegador.
  await page.route('**/api/v1/documents/*/download', (rota) => rota.fulfill(problema(423, 'downloads_travados')))
  await abrir(page, 'medica', HBA1C)
  await pedirParaBaixar(page, info)
  const baixar = page.getByRole('dialog', { name: 'Baixar o laudo de 12/08/2024' })
  await expect(baixar.getByRole('alert')).toHaveText('Downloads parados por enquanto.')
  await expect(baixar.getByText(/Os downloads voltam 24 horas depois da troca/)).toBeVisible()
  await expect(baixar.getByRole('link', { name: 'Ver o laudo' })).toBeVisible()
  await capturar(page, info, 'baixar-travado')
  await baixar.getByRole('button', { name: 'Fechar o aviso de download' }).click()
  await expect(page.getByRole('dialog', { name: '12/08/2024' })).toBeVisible()
})

test('com muitos pedidos, a tela pede para esperar e não pede o código sozinha', async ({ page }, info) => {
  test.skip(noTelefone(info), 'O mesmo balão; no telefone a folha é a mesma do código')
  let pedidosDeCodigo = 0
  await page.route('**/api/v1/auth/step-up', (rota) => {
    pedidosDeCodigo += 1
    return rota.fulfill(problema(429, null))
  })
  await abrir(page, 'medica', HBA1C)
  await pedirParaBaixar(page, info)
  const baixar = page.getByRole('dialog', { name: 'Baixar o laudo de 12/08/2024' })
  await expect(baixar.getByRole('alert')).toHaveText('Muitos pedidos desta rede em pouco tempo.')
  await expect(baixar.getByRole('button', { name: 'Pedir o código de novo' })).toBeVisible()
  await expect(baixar.getByRole('link', { name: 'Ver o laudo' })).toBeVisible()
  await capturar(page, info, 'muitos-pedidos')
  await page.waitForTimeout(500)
  expect(pedidosDeCodigo).toBe(1)
})

test('a escola nunca vê Exames: o endereço não mostra nada de exame', async ({ page }) => {
  const pedidos = contarPedidos(page)
  await abrir(page, 'escola', LISTA)
  // Para a escola, o endereço de Exames é como um endereço que não existe: "não encontramos", sem o nome da criança,
  // sem navegação e sem link para Exames.
  await expect(page.getByRole('heading', { level: 1, name: 'Não encontramos esta página' })).toBeVisible()
  await expect(page.getByText('Benício')).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Exames' })).toHaveCount(0)
  // Nada da tela de Exames: nem gráfico, nem nome de exame, nem valor.
  await expect(page.getByText(/gráfico|hemoglobina|colesterol|glicose|último valor/i)).toHaveCount(0)
  await abrir(page, 'escola', HBA1C)
  await expect(page.getByRole('heading', { level: 1, name: 'Não encontramos esta página' })).toBeVisible()
  await expect(page.getByText(/gráfico|hemoglobina|colesterol|glicose|último valor/i)).toHaveCount(0)
  // A tela nem chama a rota de exames: chamar gravaria "negado" no registro de acessos da família.
  expect(pedidos.exames).toHaveLength(0)
  expect(pedidos.series).toHaveLength(0)
})

test('com o laudo da cena aguardando, a lista avisa que os valores dele ainda não entraram', async ({ page }, info) => {
  const laudo = await criarLaudo({ cenario: 'cena', pessoa: 'medica', ate: 'lido' })
  await abrir(page, 'medica', LISTA)
  await expect(page.getByText('Aguardando confirmação')).toBeVisible()
  // "hoje", ou a data, se o laudo pronto (enviado 10 minutos antes) caiu no dia anterior, perto da meia-noite.
  await expect(
    page.getByText(/coleta em 19\/03\/2024, enviado (hoje|em \d{2}\/\d{2}\/\d{4}) por você\. Os valores dele aparecem aqui quando você confirmar o laudo\./),
  ).toBeVisible()
  const conferir = page.getByRole('link', { name: 'Conferir 2 valores' })
  await expect(conferir).toHaveAttribute('href', `/c/${FILHO}/laudo/${laudo.documentId}`)
  await capturar(page, info, 'aguardando')
  // Os valores aguardando não estão no gráfico.
  await expect(page.getByRole('img', { name: /hemoglobina glicada/ })).not.toHaveAccessibleName(/19\/03\/2024/)
})

test('depois de o laudo da cena ser confirmado, o 5,1 de 19/03/2024 entra no gráfico', async ({ page }, info) => {
  await criarLaudo({ cenario: 'cena', pessoa: 'medica', ate: 'conferido' })
  await abrir(page, 'medica', LISTA)
  await expect(page.getByRole('img', { name: /hemoglobina glicada/ })).toHaveAccessibleName(
    'Gráfico de hemoglobina glicada (HbA1c), em %: 5,2 em 11/04/2023, 5,0 em 17/10/2023, 5,1 em 19/03/2024, 5,4 em 12/08/2024',
  )
  await page.getByRole('link', { name: 'Hemoglobina glicada (HbA1c)', exact: true }).click()
  const grafico = page.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ })
  await expect(grafico.getByRole('button')).toHaveCount(4)
  await expect(grafico.getByRole('button', { name: /^5,1 %, coleta em 19\/03\/2024, Laboratório Quelvara, enviado por você/ })).toBeVisible()
  await expect(page.getByText(/4 valores, de 11\/04\/2023 a 12\/08\/2024/)).toBeVisible()
  // A escala não muda: o menor e o maior valor são os mesmos.
  await expect(page.getByText(noTelefone(info) ? /\(3,75 a 6,75 %\)/ : /de 3,75 a 6,75 %/)).toBeVisible()
  await capturar(page, info, 'depois')
})

test('sem nenhum valor conferido, o fio chega a um ponto vazado', async ({ page }, info) => {
  await page.route(`**/api/v1/children/${FILHO}/exams`, (rota) => rota.fulfill({ status: 200, contentType: 'application/json', body: '{"items":[]}' }))
  await abrir(page, 'medica', LISTA)
  await expect(page.getByRole('heading', { level: 3, name: 'Ainda não há exame conferido' })).toBeVisible()
  await expect(page.getByText('Nenhum valor conferido ainda')).toBeVisible()
  if (!noTelefone(info)) await expect(page.locator('main').getByRole('link', { name: 'Enviar documento' })).toBeVisible()
  await capturar(page, info, 'vazio')
})

test('a busca que falha diz o que houve e tenta de novo', async ({ page }, info) => {
  let falhar = true
  await page.route(`**/api/v1/children/${FILHO}/exams`, (rota) => (falhar ? rota.fulfill(problema(500, null)) : rota.continue()))
  await abrir(page, 'medica', LISTA)
  await expect(page.getByRole('alert')).toContainText('Não deu para buscar os exames')
  await expect(page.getByRole('alert')).toContainText('O servidor não respondeu')
  await capturar(page, info, 'erro')
  falhar = false
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(page.getByRole('link', { name: 'Hemoglobina glicada (HbA1c)', exact: true })).toBeVisible()
})

test('exame que não existe ou não é para esta conta: "não encontramos", sem dizer qual', async ({ page }) => {
  await abrir(page, 'medica', `${LISTA}/nao_existe_este_exame`)
  await expect(page.getByRole('heading', { name: 'Não encontramos esta página' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Todos os exames' }).first()).toBeVisible()
})

test('com o back da demonstração, sem os pontos, a lista busca a série de cada exame e mostra os gráficos pequenos', async ({ page }, info) => {
  // Não é objeto literal: o apoio ainda não declara o modo do back (duplo/LEIA.md, "back").
  const demonstracao = { lacunas: false, back: 'demonstracao' }
  await reiniciar(demonstracao)
  const pedidos = contarPedidos(page)
  await abrir(page, 'medica', LISTA)
  await expect(page.getByRole('img', { name: /^Gráfico de / })).toHaveCount(4)
  await expect(
    page.getByRole('img', { name: 'Gráfico de hemoglobina glicada (HbA1c), em %: 5,2 em 11/04/2023, 5,0 em 17/10/2023, 5,4 em 12/08/2024' }),
  ).toBeVisible()
  await expect(page.getByRole('table', { name: /com o último valor de cada um/ })).toHaveCount(0)
  // Uma série por exame, uma vez só; o gráfico grande abre com a que já veio, sem pedir de novo.
  expect(new Set(pedidos.series).size).toBe(14)
  const antes = pedidos.series.length
  await page.getByRole('link', { name: /Hemoglobina glicada/ }).first().click()
  await expect(page.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ })).toBeVisible()
  expect(pedidos.series).toHaveLength(antes)
  await semInterpretarValor(page)
  await capturar(page, info, 'lista-demonstracao')
})

test('com o back da demonstração, se a série de um exame não vem, a lista vira a tabela com o último valor de cada um', async ({ page }, info) => {
  const demonstracao = { lacunas: false, back: 'demonstracao' }
  await reiniciar(demonstracao)
  await page.route(SERIE_DA_HBA1C, (rota) => rota.fulfill({ status: 500, contentType: 'application/problem+json', body: '{}' }))
  await abrir(page, 'medica', LISTA)
  await expect(page.getByRole('table', { name: '14 exames, com o último valor de cada um' })).toBeVisible()
  await expect(page.getByRole('row', { name: /Hemoglobina glicada \(HbA1c\).* 5,4/ })).toBeVisible()
  await expect(page.getByRole('img', { name: /^Gráfico de / })).toHaveCount(0)
  await semInterpretarValor(page)
  await capturar(page, info, 'lista-hoje')
})

test('o mesmo laudo enviado duas vezes: dois valores iguais no mesmo dia escrevem o número uma vez só', async ({ page }, info) => {
  // A médica envia e confirma duas vezes o laudo de 19/03/2024 (cenário "cena") e uma vez o de 12/08/2024.
  const LEOCADIA = '01926a00-0000-7000-8000-0000000000c2'
  for (const cenario of ['cena', 'cena', 'unidade']) await criarLaudo({ cenario, pessoa: 'medica', childId: LEOCADIA, ate: 'conferido' })
  await abrir(page, 'medica', `/c/${LEOCADIA}/exames/colesterol_hdl`)
  const grafico = page.getByRole('group', { name: /^Gráfico de colesterol HDL/ })
  await expect(grafico).toBeVisible()
  await expect(grafico.getByRole('button', { name: /coleta em 19\/03\/2024/ })).toHaveCount(2)
  // O número fica escrito uma vez em volta do ponto (a camada de texto do gráfico é só para os olhos).
  await expect(grafico.getByText('49', { exact: true })).toHaveCount(1)
  await expect(grafico.getByText('55', { exact: true })).toHaveCount(1)
  await expect(page.getByText('2 laudos de 19/03/2024')).toBeVisible()
  await semInterpretarValor(page)
  await capturar(page, info, 'mesmo-dia')
})

test('com o back da dev, o laudo dela que aguarda avisa que os valores dele ainda não entraram', async ({ page }) => {
  // O back da dev não diz quantos laudos esperam nem se a leitura terminou: a tela lê a linha do tempo e avisa do
  // laudo que ela pode conferir, sem afirmar que a leitura terminou.
  const dev = { lacunas: false, back: 'dev' }
  await reiniciar(dev)
  const laudo = await criarLaudo({ cenario: 'cena', pessoa: 'medica', ate: 'lido' })
  await abrir(page, 'medica', LISTA)
  await expect(page.getByText('Aguardando confirmação')).toBeVisible()
  await expect(page.getByText(/Os valores dele aparecem aqui quando você confirmar o laudo\./)).toBeVisible()
  // Sem a contagem de valores, o botão abre o laudo, em vez de prometer quantos valores conferir.
  await expect(page.getByRole('link', { name: 'Abrir o laudo' })).toHaveAttribute('href', `/c/${FILHO}/laudo/${laudo.documentId}`)
  await expect(page.getByRole('link', { name: /^Conferir \d+ valor/ })).toHaveCount(0)
  await semInterpretarValor(page)
})

test('com o back da dev, que manda os pontos, a lista já tem os gráficos pequenos', async ({ page }) => {
  const dev = { lacunas: false, back: 'dev' }
  await reiniciar(dev)
  await abrir(page, 'medica', LISTA)
  await expect(page.getByRole('img', { name: /^Gráfico de / })).toHaveCount(4)
  await expect(
    page.getByRole('img', { name: 'Gráfico de hemoglobina glicada (HbA1c), em %: 5,2 em 11/04/2023, 5,0 em 17/10/2023, 5,4 em 12/08/2024' }),
  ).toBeVisible()
  await expect(page.getByRole('table')).toHaveCount(0)
  await semInterpretarValor(page)
})

test('no telefone, o gráfico aberto mostra a tabela que abre a mesma folha do ponto', async ({ page }, info) => {
  test.skip(!noTelefone(info), 'Só no telefone')
  await abrir(page, 'familia', HBA1C)
  await page.getByRole('button', { name: 'Abrir o valor de 17/10/2023 5,0 % Laboratório Quelvara de Análises Clínicas' }).click()
  const folha = page.getByRole('dialog', { name: '17/10/2023' })
  await expect(folha.getByText('Enviado por você, ainda sem conferência do médico.')).toBeVisible()
  await expect(folha.getByRole('link', { name: 'Ver o laudo' })).toBeVisible()
  await expect(folha.getByRole('button', { name: 'Baixar o laudo' })).toBeVisible()
  await capturar(page, info, 'ponto-mae')
  await folha.getByRole('button', { name: 'Fechar o valor de 17/10/2023' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('no telefone, tocar no gráfico atrás da folha do ponto fecha a folha', async ({ page }, info) => {
  test.skip(!noTelefone(info), 'Só no telefone')
  await abrir(page, 'familia', HBA1C)
  await pontoDe(page, '17/10/2023').tap()
  const folha = page.getByRole('dialog', { name: '17/10/2023' })
  await expect(folha).toBeVisible()
  const caixa = await folha.boundingBox()
  if (!caixa) throw new Error('A folha do ponto não apareceu')
  // Acima da folha, onde o gráfico continua à vista (o véu é transparente).
  await page.touchscreen.tap(195, Math.max(8, Math.round(caixa.y / 2)))
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('quem não pode abrir a página do laudo lê que ela não abre, no lugar de "Ver o laudo", sem regra de acesso', async ({ page }, info) => {
  await trocarPontos(page, (pontos) => pontos.map((p) => (p['dataColeta'] === '2023-10-17' ? { ...p, podeAbrir: false } : p)))
  await abrir(page, 'medica', HBA1C)
  await pontoDe(page, '17/10/2023').click()
  const valor = page.getByRole('dialog', { name: '17/10/2023' })
  await expect(valor).toBeVisible()
  await expect(valor.getByRole('link', { name: 'Ver o laudo' })).toHaveCount(0)
  await expect(valor.getByText('A página deste laudo não abre para a sua conta.', { exact: true })).toBeVisible()
  // A tela não afirma quem abre nem manda pedir liberação: depende do perfil e do back.
  await expect(valor).not.toContainText(/quem enviou|peça à família|liberar/)
  // O porquê não diz nada do laudo.
  await expect(valor.getByText(/^A página deste laudo/)).not.toContainText(/\d/)
  await semInterpretarValor(page)
  if (noTelefone(info)) return
  await page.keyboard.press('Escape')
  const linha = page.getByRole('row', { name: /^17\/10\/2023/ })
  await expect(linha).toContainText('Não abre para a sua conta')
  await expect(linha.getByRole('link')).toHaveCount(0)
  // As outras linhas continuam com o link.
  await expect(page.getByRole('link', { name: 'Ver o laudo de 12/08/2024' })).toBeVisible()
})

test('a linha da tabela e o ponto são a mesma coleta: o mouse na linha acende o ponto, e o valor aberto marca a linha', async ({ page }, info) => {
  test.skip(noTelefone(info), 'Mouse: no computador')
  await abrir(page, 'medica', HBA1C)
  const linha = page.getByRole('row', { name: /^17\/10\/2023/ })
  const ponto = pontoDe(page, '17/10/2023')
  await linha.hover()
  const resumo = page.locator('[data-resumo-do-ponto]')
  await expect(resumo).toContainText('17/10/2023')
  await expect(resumo).toContainText('5,0 %')
  // Da tabela não se clica no ponto: o resumo não manda clicar.
  await expect(resumo).not.toContainText('para ver mais')
  await expect.poll(() => estilo(ponto.locator('circle').last(), 'fill')).toBe(FORTE)
  await page.mouse.move(1, 1)
  await expect(resumo).toHaveCount(0)
  await expect(linha).not.toHaveAttribute('aria-current', 'true')
  await ponto.click()
  await expect(page.getByRole('dialog', { name: '17/10/2023' })).toBeVisible()
  await expect(linha).toHaveAttribute('aria-current', 'true')
  await page.keyboard.press('Escape')
  await expect(linha).not.toHaveAttribute('aria-current', 'true')
})

test('o balão do valor abre inteiro dentro da janela, no primeiro e no último ponto, também na janela baixa', async ({ page }, info) => {
  test.skip(noTelefone(info), 'O balão é do computador')
  for (const janela of [{ width: 1440, height: 900 }, { width: 1366, height: 650 }]) {
    await page.setViewportSize(janela)
    await abrir(page, 'medica', HBA1C)
    for (const data of ['11/04/2023', '12/08/2024']) {
      await pontoDe(page, data).click()
      const balao = page.getByRole('dialog', { name: data })
      await expect(balao).toBeVisible()
      // Espera a entrada (opacidade e 4 px) terminar antes de medir.
      await balao.evaluate((no) => Promise.all(no.getAnimations().map((a) => a.finished)))
      const caixa = await balao.boundingBox()
      if (!caixa) throw new Error(`O balão de ${data} não apareceu`)
      expect(caixa.x).toBeGreaterThanOrEqual(0)
      expect(caixa.x + caixa.width).toBeLessThanOrEqual(janela.width)
      expect(caixa.y).toBeGreaterThanOrEqual(0)
      expect(caixa.y + caixa.height).toBeLessThanOrEqual(janela.height)
      await page.keyboard.press('Escape')
      await expect(page.getByRole('dialog')).toHaveCount(0)
    }
  }
})

test('um ponto só: o gráfico abre, sem linha para desenhar, e o valor abre', async ({ page }) => {
  await trocarPontos(page, (pontos) => pontos.slice(-1))
  await abrir(page, 'medica', HBA1C)
  const grafico = page.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ })
  await expect(grafico.getByRole('button')).toHaveCount(1)
  await expect(page.getByText(/1 valor, em 12\/08\/2024/)).toBeVisible()
  await pontoDe(page, '12/08/2024').click()
  await expect(page.getByRole('dialog', { name: '12/08/2024' })).toBeVisible()
  await semRolagemDeLado(page)
})

test('duas coletas no mesmo dia: os dois pontos ficam no gráfico e cada um abre o seu valor', async ({ page }) => {
  await trocarPontos(page, (pontos) => {
    const [primeiro, segundo, ...resto] = pontos
    if (!primeiro || !segundo) throw new Error('A série da hemoglobina glicada mudou')
    return [primeiro, { ...segundo, dataColeta: primeiro['dataColeta'] }, ...resto]
  })
  await abrir(page, 'medica', HBA1C)
  const doMesmoDia = pontoDe(page, '11/04/2023')
  await expect(doMesmoDia).toHaveCount(2)
  // Pelo teclado: os dois pontos dividem o mesmo lugar, e cada um tem o seu alvo.
  for (const [i, valor] of [[0, '5,2'], [1, '5,0']] as const) {
    await doMesmoDia.nth(i).focus()
    await page.keyboard.press('Enter')
    const aberto = page.getByRole('dialog', { name: '11/04/2023' })
    await expect(aberto).toBeVisible()
    await expect(aberto).toContainText(valor)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    // O foco volta ao ponto que abriu antes de o teclado ir ao outro.
    await expect(doMesmoDia.nth(i)).toBeFocused()
  }
  await semRolagemDeLado(page)
})

test('na lista, a mesma coleta repetida não quebra o gráfico pequeno', async ({ page }) => {
  // Duas coletas no mesmo dia e com o mesmo valor caem no mesmo lugar: a chave de cada ponto não pode repetir (o
  // guarda do teste falha com o aviso de chave repetida que o React escreve no console).
  await page.route(ROTA_DA_LISTA, async (rota) => {
    const resposta = await rota.fetch()
    const corpo = (await resposta.json()) as { items: Item[] }
    for (const exame of corpo.items) {
      const pontos = exame['pontos']
      if (exame['exameId'] === 'hemoglobina_glicada' && Array.isArray(pontos) && pontos[0]) exame['pontos'] = [pontos[0], ...pontos]
    }
    await rota.fulfill({ response: resposta, json: corpo })
  })
  await abrir(page, 'medica', LISTA)
  await expect(
    page.getByRole('img', { name: /^Gráfico de hemoglobina glicada \(HbA1c\), em %: 5,2 em 11\/04\/2023, 5,2 em 11\/04\/2023, / }),
  ).toBeVisible()
})

test('valores iguais: os pontos ficam no meio e a escala diz de onde a onde', async ({ page }) => {
  await trocarPontos(page, (pontos) => pontos.map((p) => ({ ...p, valor: 5.2 })))
  await abrir(page, 'medica', HBA1C)
  await expect(page.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ }).getByRole('button')).toHaveCount(3)
  await expect(page.getByText(/3,9 a 6,5 %/)).toBeVisible()
  await semInterpretarValor(page)
  await semRolagemDeLado(page)
})

test('um ponto sem valor fica fora do gráfico e da tabela, e os outros continuam', async ({ page }, info) => {
  // O de 17/10/2023 chega sem valor: os de 11/04/2023 e 12/08/2024 são desenhados, e nada vira "NaN" nem zero.
  await trocarPontos(page, (pontos) => pontos.map((p) => (p['dataColeta'] === '2023-10-17' ? { ...p, valor: null } : p)))
  await abrir(page, 'medica', HBA1C)
  const grafico = page.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ })
  await expect(grafico.getByRole('button')).toHaveCount(2)
  await expect(pontoDe(page, '11/04/2023')).toHaveCount(1)
  await expect(pontoDe(page, '12/08/2024')).toHaveCount(1)
  await expect(pontoDe(page, '17/10/2023')).toHaveCount(0)
  await expect(page.getByText(/2 valores, de 11\/04\/2023 a 12\/08\/2024/)).toBeVisible()
  // A escala vem só dos dois valores: de um quarto abaixo de 5,2 a um quarto acima de 5,4.
  await expect(page.getByText(/3,9 a 6,75 %/)).toBeVisible()
  if (noTelefone(info)) {
    await expect(page.getByRole('heading', { name: /^Os 2 valores/ })).toBeVisible()
    await expect(page.getByRole('button', { name: /^Abrir o valor de / })).toHaveCount(2)
  } else {
    await expect(page.getByRole('heading', { name: 'Os 2 valores, em tabela' })).toBeVisible()
    await expect(page.getByRole('table').getByRole('row')).toHaveCount(3)
    await expect(page.getByRole('row', { name: /^17\/10\/2023/ })).toHaveCount(0)
  }
  await expect(page.locator('main')).not.toContainText(/NaN|undefined/)
  await semRolagemDeLado(page)
})

for (const fuso of ['Pacific/Kiritimati', 'Pacific/Pago_Pago']) {
  test.describe(`no fuso ${fuso}`, () => {
    test.use({ timezoneId: fuso })
    test('as datas de coleta não mudam de dia', async ({ page }, info) => {
      await abrir(page, 'medica', HBA1C)
      for (const data of ['11/04/2023', '17/10/2023', '12/08/2024']) await expect(pontoDe(page, data)).toHaveCount(1)
      await expect(page.getByText(/3 valores, de 11\/04\/2023 a 12\/08\/2024/)).toBeVisible()
      if (!noTelefone(info)) await expect(page.getByRole('row', { name: /^17\/10\/2023/ })).toBeVisible()
    })
  })
}
