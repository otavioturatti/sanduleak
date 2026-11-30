// Enviar e conferir (maquetes/10-enviar.html e 20-conferir.html), contra o servidor falso, no computador e no telefone.
// No computador quem envia é a Dra. Iolanda; no telefone, a mãe. O PDF da cena é montado com as páginas do acervo
// fictício (duplo/acervo): o servidor falso reconhece "laudo01" nele e segue o cenário "cena".
// Com CAPTURAS_DO_FLUXO no ambiente, cada estado vira uma captura (<pasta>/<estado>-c.png ou -t.png), para comparar
// com os quadros das maquetes.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import type { Page } from '@playwright/test'
import { pdfDeExemplo } from '../src/telas/enviar/pdfDeExemplo.ts'
import { avancarRelogio, criarLaudo, proximoEnvio, reiniciar } from './apoio/duplo.ts'
import { CRIANCA, IDS_DO_ESTADO_BASE, entrarComo } from './apoio/entrar.ts'
import { expect, test } from './apoio/teste.ts'

const ACERVO = path.join(import.meta.dirname, '..', 'duplo', 'acervo')
const CAPTURAS = process.env.CAPTURAS_DO_FLUXO
const FILHO = CRIANCA.childId
const backReal = process.env.E2E_BACK_REAL === '1'
/** A rede caiu de verdade: o navegador escreve a queda no console, e aqui ela é de propósito. */
const QUEDA_DE_REDE = /net::ERR_INTERNET_DISCONNECTED/

function noTelefone(): boolean {
  return test.info().project.name === 'telefone'
}

/** Quem envia em cada tamanho: a médica no computador, a mãe no telefone. */
function quemEnvia(): 'medica' | 'familia' {
  return noTelefone() ? 'familia' : 'medica'
}

function pdfDaCena(): { name: string; mimeType: string; buffer: Buffer } {
  const paginas = ['laudo01-p1.png', 'laudo01-p2.png'].map((nome) => readFileSync(path.join(ACERVO, nome)))
  return {
    name: 'laudo-quelvara-2024-03.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from(pdfDeExemplo(paginas, 'Laudo Quelvara laudo01, documento ficticio')),
  }
}

async function esperarOPapel(page: Page): Promise<void> {
  const papel = page.getByRole('img', { name: /^Página \d/ }).first()
  await expect(papel).toBeVisible()
  await papel.evaluate((imagem) => (imagem as HTMLImageElement).decode().catch(() => undefined))
}

async function capturar(page: Page, pasta: '10-enviar' | '20-conferir', nome: string): Promise<void> {
  if (!CAPTURAS) return
  const destino = path.join(CAPTURAS, pasta)
  mkdirSync(destino, { recursive: true })
  await page.waitForTimeout(250)
  await page.screenshot({ path: path.join(destino, `${nome}-${noTelefone() ? 't' : 'c'}.png`) })
}

async function abrirOEnvio(page: Page, quem: 'medica' | 'familia' = quemEnvia()): Promise<void> {
  await entrarComo(page, quem, `/c/${FILHO}/enviar?parado=1`)
  await expect(page.getByRole('heading', { level: 2, name: noTelefone() ? 'Enviar documento' : 'Escolha o documento em PDF' })).toBeVisible()
}

async function abrirOLaudo(page: Page, cenario: string, pessoa: 'medica' | 'familia' = quemEnvia(), ate: 'lido' | 'conferido' = 'lido', quemAbre = pessoa): Promise<string> {
  const laudo = await criarLaudo({ cenario, pessoa, ate })
  await entrarComo(page, quemAbre, `/c/${laudo.childId}/laudo/${laudo.documentId}?parado=1`)
  return laudo.documentId
}

/** O campo do valor da vez (o rótulo traz o nome do exame para o leitor de tela). */
function campoDoValor(page: Page) {
  return page.getByRole('textbox', { name: /^Valor que está no laudo/ }).first()
}

/**
 * A linha do valor decidido, pelo título em negrito ("Hemoglobina glicada: 5,1 %." no computador, sem o ponto no
 * telefone). A frase que o leitor de tela ouve ao guardar repete o mesmo texto: a busca fica no negrito da linha.
 */
function decidido(page: Page, titulo: RegExp) {
  return page.locator('strong').filter({ hasText: titulo })
}

/** O botão "Confirmar laudo" (no telefone ele mora na doca e traz o que falta no próprio texto). */
function confirmarLaudo(page: Page) {
  return page.getByRole('button', { name: /^Confirmar laudo/ })
}

test.beforeEach(async () => {
  test.skip(backReal, 'Usa as rotas de controle do servidor falso (reiniciar, laudo pronto, próximo envio, relógio)')
  await reiniciar()
})

/** Tira do registro de erros as quedas de rede provocadas pelo roteiro. */
function esquecerAsQuedas(erros: string[]): void {
  erros.splice(0, erros.length, ...erros.filter((e) => !QUEDA_DE_REDE.test(e)))
}

/** Uma trava para um pedido: ele só segue quando o roteiro solta. */
function trava(): { esperar: Promise<void>; soltar: () => void } {
  let soltar = () => {}
  const esperar = new Promise<void>((pronto) => {
    soltar = pronto
  })
  return { esperar, soltar }
}

/** Decide os dois valores da cena (5,1 e o GAMA GT sem gráfico) e espera o "Confirmar laudo" ligar. */
async function decidirACena(page: Page): Promise<void> {
  await campoDoValor(page).fill('5,1')
  await campoDoValor(page).press('Enter')
  await expect(decidido(page, /^Hemoglobina glicada: 5,1\s%\.?$/)).toBeVisible()
  await page.getByRole('button', { name: 'Guardar sem gráfico' }).click()
  await expect(decidido(page, /^GAMA GT: guardado sem gráfico\.?$/)).toBeVisible()
  await expect(confirmarLaudo(page)).not.toHaveAttribute('aria-disabled', 'true')
}

/** Espera a página no visor (de qualquer tela que mostra o papel) e a imagem decodificada. */
async function esperarOVisor(page: Page): Promise<void> {
  const papel = page.locator('[aria-roledescription="visor do papel"] img').first()
  await expect(papel).toBeVisible()
  await papel.evaluate((imagem) => (imagem as HTMLImageElement).decode().catch(() => undefined))
}

/** O papel dentro do visor: a largura da janela, a do papel e onde ele começa. */
async function medirOPapel(page: Page) {
  return page.locator('[aria-roledescription="visor do papel"]').first().evaluate((janela) => {
    const papel = janela.querySelector('img')
    const a = janela.getBoundingClientRect()
    const b = papel?.getBoundingClientRect()
    return {
      janela: janela.clientWidth,
      papel: b?.width ?? 0,
      topo: b ? b.top - a.top - janela.clientTop : -1,
      esquerda: b ? b.left - a.left - janela.clientLeft : -1,
    }
  })
}

test('no computador o papel abre com a página inteira na largura do visor, do alto; "Página inteira" volta a ele', async ({ page }) => {
  test.skip(noTelefone(), 'No telefone o papel abre em tamanho de leitura')
  await entrarComo(page, 'medica', `/c/${FILHO}/laudo/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}?parado=1`)
  await esperarOVisor(page)
  const inicio = await medirOPapel(page)
  expect(Math.abs(inicio.papel - inicio.janela)).toBeLessThanOrEqual(1)
  expect(Math.abs(inicio.topo)).toBeLessThanOrEqual(1)
  expect(Math.abs(inicio.esquerda)).toBeLessThanOrEqual(1)
  const inteira = page.getByRole('button', { name: 'Página inteira' })
  await expect(inteira).toBeDisabled()

  await page.getByRole('button', { name: 'Mais perto' }).click()
  expect((await medirOPapel(page)).papel).toBeGreaterThan(inicio.janela + 10)
  await expect(inteira).toBeEnabled()
  await inteira.click()
  const deNovo = await medirOPapel(page)
  expect(Math.abs(deNovo.papel - deNovo.janela)).toBeLessThanOrEqual(1)
  expect(Math.abs(deNovo.topo)).toBeLessThanOrEqual(1)
  await expect(inteira).toBeDisabled()
})

test('no telefone o papel abre em tamanho de leitura, no alto à esquerda', async ({ page }) => {
  test.skip(!noTelefone(), 'Só no telefone')
  await entrarComo(page, 'familia', `/c/${FILHO}/registro/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}?parado=1`)
  await esperarOVisor(page)
  const papel = await medirOPapel(page)
  expect(papel.papel).toBeGreaterThan(papel.janela + 100)
  expect(Math.abs(papel.topo)).toBeLessThanOrEqual(1)
  expect(Math.abs(papel.esquerda)).toBeLessThanOrEqual(1)
})

test('o laudo ocupa a altura da janela: a página não rola, e o papel e a coluna rolam por dentro', async ({ page }) => {
  test.skip(noTelefone(), 'No telefone a conferência é uma lista que rola com o papel preso no alto')
  for (const [largura, altura] of [
    [1920, 900],
    [1366, 650],
  ] as const) {
    await page.setViewportSize({ width: largura, height: altura })
    await abrirOLaudo(page, 'cena', 'medica')
    await expect(page.getByRole('heading', { level: 2, name: '2 valores para conferir' })).toBeVisible()
    await esperarOPapel(page)
    const medida = await page.evaluate(() => ({ pagina: document.documentElement.scrollHeight, janela: window.innerHeight }))
    expect(medida.pagina, `a página não rola em ${largura} x ${altura}`).toBeLessThanOrEqual(medida.janela)
    // O visor vai até 20 px do pé da janela; a barra do papel fica à vista.
    await expect(page.getByRole('button', { name: 'Mais perto' })).toBeInViewport({ ratio: 1 })
    if (altura === 650) {
      // A coluna não cabe: ela rola por dentro e entra na ordem do teclado.
      const coluna = page.getByRole('region', { name: '2 valores para conferir' })
      await expect(coluna).toBeVisible()
      expect(await coluna.evaluate((no) => no.scrollHeight > no.clientHeight)).toBe(true)
    }
  }
  // O laudo da família visto pela médica e o registro aberto seguem a mesma regra.
  for (const caminho of [`/c/${FILHO}/laudo/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}`, `/c/${FILHO}/registro/${IDS_DO_ESTADO_BASE.documentoAntigoDeAbril}`]) {
    await entrarComo(page, 'medica', `${caminho}?parado=1`)
    await esperarOVisor(page)
    const medida = await page.evaluate(() => ({ pagina: document.documentElement.scrollHeight, janela: window.innerHeight }))
    expect(medida.pagina, caminho).toBeLessThanOrEqual(medida.janela)
  }
})

test('a cena: envia o PDF, acompanha a leitura, confere os dois valores, confirma e vê o fecho', async ({ page, semProblemaDeAcessibilidade }) => {
  test.setTimeout(120_000)
  await abrirOEnvio(page)
  await capturar(page, '10-enviar', 'escolher')
  await semProblemaDeAcessibilidade()

  await page.locator('input[type=file]').setInputFiles(pdfDaCena())
  await expect(page.getByRole('heading', { level: 2, name: 'Confira antes de enviar' })).toBeVisible()
  await expect(page.getByText(/PDF, 2 páginas, \d+ KB/)).toBeVisible()
  await esperarOPapel(page)
  await capturar(page, '10-enviar', 'previa')

  // Enviando: o envio demora um pouco de propósito, para a tela ser vista.
  await page.route('**/api/v1/children/*/documents', async (rota) => {
    await new Promise((pronto) => setTimeout(pronto, 1500))
    await rota.continue()
  })
  await page.getByRole('button', { name: 'Enviar', exact: true }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Enviando o documento' })).toBeVisible()
  await capturar(page, '10-enviar', 'enviando')
  await expect(page).toHaveURL(/\/laudo\//, { timeout: 15_000 })
  await page.unroute('**/api/v1/children/*/documents')

  // Lendo: a página 1 lida, a 2 sendo lida; o papel vem do arquivo que ainda está no aparelho.
  await expect(page.getByRole('heading', { level: 2, name: 'Lendo o documento' })).toBeVisible()
  await avancarRelogio(9_500)
  await expect(page.getByRole('heading', { name: 'Lendo a página 2 de 2' })).toBeVisible({ timeout: 15_000 })
  if (!noTelefone()) await esperarOPapel(page)
  await capturar(page, '10-enviar', 'lendo')
  await avancarRelogio(5_000)

  // A conferência: 2 valores em dúvida, o campo vazio e "Confirmar laudo" desligado.
  await expect(page.getByRole('heading', { level: 2, name: '2 valores para conferir' })).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('51 %', { exact: true })).toBeVisible()
  await expect(confirmarLaudo(page)).toHaveAttribute('aria-disabled', 'true')
  await expect(page.getByText(/Faltam 2 decisões/).first()).toBeVisible()
  await expect(page).toHaveTitle(/Conferir laudo/)
  await esperarOPapel(page)
  if (!noTelefone()) await expect(campoDoValor(page)).toBeFocused()
  await capturar(page, '20-conferir', 'cena-vazio')
  await semProblemaDeAcessibilidade()

  await campoDoValor(page).fill('5,1')
  await capturar(page, '20-conferir', 'cena')
  await campoDoValor(page).press('Enter')
  await expect(decidido(page, /^Hemoglobina glicada: 5,1\s%\.?$/)).toBeVisible()
  await expect(page.getByText(/Falta 1 decisão/).first()).toBeVisible()
  // O foco foi para a decisão do valor seguinte.
  await expect(page.getByRole('button', { name: 'Guardar sem gráfico' })).toBeFocused()
  await capturar(page, '20-conferir', 'guardado')

  await page.getByRole('button', { name: 'Guardar sem gráfico' }).click()
  await expect(decidido(page, /^GAMA GT: guardado sem gráfico\.?$/)).toBeVisible()
  await expect(confirmarLaudo(page)).not.toHaveAttribute('aria-disabled', 'true')
  await capturar(page, '20-conferir', 'decidido')

  // "Ver" abre os valores lidos sem dúvida; "Mudar" abre o campo de um deles (e cancelar volta).
  const verPagina = noTelefone() ? 'Ver os 6 valores lidos sem dúvida da página 2' : 'Ver os 15 valores lidos sem dúvida da página 1'
  await page.getByRole('button', { name: verPagina }).click()
  await capturar(page, '20-conferir', noTelefone() ? 'pagina-2' : 'aberto')
  const umValor = noTelefone() ? /^Ferritina, 41,7/ : /^Colesterol total, 156/
  await page.getByRole('button', { name: umValor }).click()
  await expect(page.getByRole('heading', { name: noTelefone() ? 'Mudar Ferritina' : 'Mudar Colesterol total' })).toBeVisible()
  await page.getByRole('button', { name: 'Cancelar' }).click()
  await page.getByRole('button', { name: /^Fechar os valores lidos sem dúvida/ }).click()

  await confirmarLaudo(page).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo conferido' })).toBeVisible()
  await expect(page).toHaveTitle(/Laudo/)
  await expect(page).not.toHaveTitle(/Conferir laudo/)
  await expect(page.getByText('22 valores conferidos estão em Exames.')).toBeVisible()
  await expect(page.getByText(/1 ficou guardado sem gráfico, o.GAMA.GT\./)).toBeVisible()
  await expect(page.getByRole('link', { name: 'Ver em Exames' })).toBeVisible()
  if (noTelefone()) await expect(page.getByText(/Enviado por você, ainda sem conferência do médico\./)).toBeVisible()
  else await expect(page.getByText('Coleta em 19/03/2024. Enviado e conferido por você.')).toBeVisible()
  await capturar(page, '20-conferir', 'confirmado')
  await semProblemaDeAcessibilidade()
})

test('sair no meio da leitura e voltar: a decisão guardada continua, e a tela segue de onde parou', async ({ page }) => {
  test.setTimeout(90_000)
  await abrirOEnvio(page)
  await page.locator('input[type=file]').setInputFiles(pdfDaCena())
  await page.getByRole('button', { name: 'Enviar', exact: true }).click()
  await expect(page).toHaveURL(/\/laudo\//, { timeout: 15_000 })
  const endereco = new URL(page.url()).pathname

  // Sai durante a leitura: o documento já está na linha do tempo.
  await page.getByRole('link', { name: noTelefone() ? 'Voltar' : 'Voltar à linha do tempo', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/c/${FILHO}$`))
  await avancarRelogio(15_000)

  // Volta (até pelo endereço, sem o arquivo no aparelho): a página vem do back e a conferência está lá.
  await page.goto(`${endereco}?parado=1`)
  await expect(page.getByRole('heading', { level: 2, name: '2 valores para conferir' })).toBeVisible({ timeout: 15_000 })
  await esperarOPapel(page)
  await campoDoValor(page).fill('5.1')
  await campoDoValor(page).press('Enter')
  await expect(decidido(page, /^Hemoglobina glicada: 5,1\s%\.?$/)).toBeVisible()

  await page.goto(`/c/${FILHO}?parado=1`)
  await page.goto(`${endereco}?parado=1`)
  await expect(decidido(page, /^Hemoglobina glicada: 5,1\s%\.?$/)).toBeVisible()
  await expect(page.getByText(/Falta 1 decisão/).first()).toBeVisible()
})

test('a leitura que demora: "Ainda lendo" depois de uns 30 s, e a tela para de consultar depois de 6 minutos', async ({ page }) => {
  await page.clock.install()
  await abrirOEnvio(page)
  await proximoEnvio('preso')
  await page.locator('input[type=file]').setInputFiles(pdfDaCena())
  await page.getByRole('button', { name: 'Enviar', exact: true }).click()
  await expect(page).toHaveURL(/\/laudo\//, { timeout: 15_000 })
  await avancarRelogio(6_000)
  await expect(page.getByRole('heading', { name: /^Lendo a página 1 de 1/ })).toBeVisible({ timeout: 15_000 })
  await page.clock.fastForward(31_000)
  await expect(page.getByRole('heading', { name: /^Ainda lendo a página 1 de 1/ })).toBeVisible()
  await capturar(page, '10-enviar', 'demorando')
  await page.clock.fastForward(6 * 60_000)
  await expect(page.getByRole('heading', { name: 'Esta tela parou de consultar' })).toBeVisible({ timeout: 15_000 })
  await capturar(page, '10-enviar', 'espera')
  await page.getByRole('button', { name: 'Ver se a leitura andou' }).click()
  await expect(page.getByRole('heading', { name: 'Esta tela parou de consultar' })).toBeHidden()
})

test('página inteira em dúvida: um valor por vez, a pergunta "É 51 mesmo?" e os decididos numa linha', async ({ page }) => {
  await abrirOLaudo(page, 'pagina-inteira')
  await expect(page.getByRole('heading', { level: 2, name: '17 valores para conferir' })).toBeVisible()
  await expect(page.getByText(/de 17/).first()).toBeVisible()
  await campoDoValor(page).fill('82')
  await campoDoValor(page).press('Enter')
  await expect(page.getByText(/1 valor decidido/)).toBeVisible()

  // A hemoglobina glicada foi lida 51: escrever o mesmo número faz a tela perguntar antes de guardar.
  await expect(page.getByRole('heading', { name: 'Hemoglobina glicada (HbA1c)' })).toBeVisible()
  await campoDoValor(page).fill('51')
  await campoDoValor(page).press('Enter')
  await expect(page.getByText('É 51 mesmo?')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Sim, guardar 51 %' })).toBeVisible()
  await esperarOPapel(page)
  await capturar(page, '20-conferir', 'pagina-inteira')
  await page.getByRole('button', { name: 'Escrever de novo' }).click()
  await expect(campoDoValor(page)).toHaveValue('')
  await campoDoValor(page).fill('5,1')
  await campoDoValor(page).press('Enter')
  await expect(page.getByText(/2 valores decididos/)).toBeVisible()
  await expect(page.getByText(/Faltam 15 decisões/).first()).toBeVisible()
})

test('dois Enter não passam por cima de "É 51 mesmo?": confirmar é sempre o botão "Sim"', async ({ page }) => {
  await abrirOLaudo(page, 'pagina-inteira')
  await campoDoValor(page).fill('82')
  await campoDoValor(page).press('Enter')
  await expect(page.getByText(/1 valor decidido/)).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Hemoglobina glicada (HbA1c)' })).toBeVisible()

  // Dois Enter seguidos, como quem aperta por hábito: o primeiro abre a pergunta e leva o foco à resposta segura;
  // o segundo cai em "Escrever de novo", que limpa o campo. Nada é guardado.
  await campoDoValor(page).fill('51')
  await campoDoValor(page).press('Enter')
  await expect(page.getByText('É 51 mesmo?')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Escrever de novo' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByText('É 51 mesmo?')).toBeHidden()
  await expect(campoDoValor(page)).toHaveValue('')
  await expect(page.getByText(/1 valor decidido/)).toBeVisible()
  await expect(decidido(page, /^Hemoglobina glicada: 51\s%\.?$/)).toHaveCount(0)

  // Enter de novo no campo, com a pergunta aberta: o foco volta para a resposta segura, e a pergunta continua.
  await campoDoValor(page).fill('51')
  await campoDoValor(page).press('Enter')
  await expect(page.getByText('É 51 mesmo?')).toBeVisible()
  await campoDoValor(page).press('Enter')
  await expect(page.getByText('É 51 mesmo?')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Escrever de novo' })).toBeFocused()
  await expect(page.getByText(/1 valor decidido/)).toBeVisible()

  // Só o botão confirma.
  await page.getByRole('button', { name: 'Sim, guardar 51 %' }).click()
  await expect(page.getByText(/2 valores decididos/)).toBeVisible()
})

test('Enter segurado: depois de guardar, o mesmo Enter não aciona o controle seguinte', async ({ page }) => {
  test.skip(noTelefone(), 'Teclado físico: no computador')
  await abrirOLaudo(page, 'cena')
  await campoDoValor(page).fill('5,1')
  await campoDoValor(page).focus()
  await page.keyboard.down('Enter')
  await expect(decidido(page, /^Hemoglobina glicada: 5,1\s%\.?$/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Guardar sem gráfico' })).toBeFocused()
  // A tecla continua apertada: o navegador repete o Enter, agora em "Guardar sem gráfico".
  await page.keyboard.down('Enter')
  await page.keyboard.down('Enter')
  await page.keyboard.up('Enter')
  await expect(page.getByText(/Falta 1 decisão/).first()).toBeVisible()
  await expect(decidido(page, /^GAMA GT: guardado sem gráfico\.?$/)).toHaveCount(0)
  // Um Enter novo, sim, guarda.
  await page.keyboard.press('Enter')
  await expect(decidido(page, /^GAMA GT: guardado sem gráfico\.?$/)).toBeVisible()
})

test('ponto com três casas: a tela não escolhe, e as duas leituras são respostas de mesmo peso', async ({ page }) => {
  await abrirOLaudo(page, 'cena')
  await expect(page.getByRole('heading', { level: 2, name: '2 valores para conferir' })).toBeVisible()
  // "5.100" pode ser 5,1 ou 5100: a nota diz as duas enquanto se digita, sem propor nenhuma.
  await campoDoValor(page).fill('5.100')
  await expect(page.getByText('O ponto pode separar decimais ou milhares: 5,1 ou 5100.')).toBeVisible()
  await expect(page.getByText(/Será guardado como/)).toHaveCount(0)
  await campoDoValor(page).press('Enter')
  await expect(page.getByText('O ponto separa decimais ou milhares?')).toBeVisible()
  const decimal = page.getByRole('button', { name: /^Guardar 5,1\s%$/ })
  const milhar = page.getByRole('button', { name: /^Guardar 5100\s%$/ })
  await expect(decimal).toBeVisible()
  await expect(milhar).toBeVisible()
  // Mesmo peso: o mesmo desenho nos dois, e nenhum é o principal da tela.
  expect(await decimal.getAttribute('class')).toBe(await milhar.getAttribute('class'))
  await expect(page.getByRole('button', { name: 'Escrever de novo' })).toBeFocused()
  // Enter no campo com a pergunta aberta não escolhe nenhuma das duas.
  await campoDoValor(page).press('Enter')
  await expect(page.getByText('O ponto separa decimais ou milhares?')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Escrever de novo' })).toBeFocused()
  await expect(decidido(page, /^Hemoglobina glicada: /)).toHaveCount(0)
  await decimal.click()
  await expect(decidido(page, /^Hemoglobina glicada: 5,1\s%\.?$/)).toBeVisible()
  await expect(page.getByText(/Falta 1 decisão/).first()).toBeVisible()
})

test('registro à mão: o leitor não leu, e quem enviou informa tipo e data', async ({ page }) => {
  await abrirOLaudo(page, 'sem-leitura')
  await expect(page.getByRole('heading', { level: 2, name: 'O leitor não conseguiu ler' })).toBeVisible()
  await esperarOPapel(page)
  const registrar = page.getByRole('button', { name: 'Registrar tipo e data' })
  await expect(registrar).toHaveAttribute('aria-disabled', 'true')
  await page.getByRole('textbox', { name: 'Tipo do documento' }).fill('Laudo de exames, Laboratório Quelvara')
  await page.getByRole('textbox', { name: 'Data do documento' }).fill('19032024')
  await expect(page.getByRole('textbox', { name: 'Data do documento' })).toHaveValue('19/03/2024')
  await capturar(page, '10-enviar', 'sem-leitura')
  await registrar.click()
  await expect(page.getByRole('heading', { level: 2, name: 'Tipo e data registrados' })).toBeVisible()
  await expect(page.getByText('Data do documento: 19/03/2024. Registrado à mão.')).toBeVisible()
})

test('recusas: o arquivo que não é PDF não sai do aparelho; o que o leitor recusa fica com o motivo', async ({ page }) => {
  await abrirOEnvio(page)
  if (noTelefone()) {
    await page.locator('input[type=file]').setInputFiles({ name: 'foto-do-laudo.jpg', mimeType: 'image/jpeg', buffer: Buffer.from([0xff, 0xd8, 0xff, 0xd9]) })
    await expect(page.getByRole('heading', { name: 'Este arquivo não é PDF' })).toBeVisible()
  } else {
    // 51 MB: passa do limite do back e nem chega a sair do computador.
    const grande = path.join(tmpdir(), 'laudo-quelvara-completo.pdf')
    writeFileSync(grande, Buffer.alloc(51 * 1024 * 1024, 0x20))
    await page.locator('input[type=file]').setInputFiles(grande)
    await expect(page.getByRole('heading', { name: 'Este arquivo passa de 50 MB' })).toBeVisible()
    await expect(page.getByText('laudo-quelvara-completo.pdf tem 51 MB. Nada foi enviado.')).toBeVisible()
    await capturar(page, '10-enviar', 'recusa')
  }

  // O leitor recusa depois do envio: a pessoa vê o motivo e pode enviar outro.
  await proximoEnvio('recusado')
  await page.locator('input[type=file]').setInputFiles(pdfDaCena())
  await page.getByRole('button', { name: 'Enviar', exact: true }).click()
  await expect(page).toHaveURL(/\/laudo\//, { timeout: 15_000 })
  await avancarRelogio(3_000)
  await expect(page.getByRole('heading', { level: 2, name: 'O arquivo não foi aceito' })).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('O leitor não conseguiu abrir este PDF.')).toBeVisible()
  if (noTelefone()) await capturar(page, '10-enviar', 'recusa')
  await page.getByRole('link', { name: 'Enviar outro arquivo' }).click()
  await expect(page).toHaveURL(new RegExp(`/c/${FILHO}/enviar$`))
})

test('o envio que não deu certo: leitor fora do ar e conexão que caiu', async ({ page, errosDaPagina }) => {
  await abrirOEnvio(page)
  await page.locator('input[type=file]').setInputFiles(pdfDaCena())
  await proximoEnvio('motor-fora')
  await page.getByRole('button', { name: 'Enviar', exact: true }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'O envio não foi feito' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'O leitor de laudos não respondeu' })).toBeVisible()
  if (!noTelefone()) {
    await esperarOPapel(page)
    await capturar(page, '10-enviar', 'falha')
  }

  // A conexão cai no meio do envio: o arquivo continua escolhido e dá para tentar de novo.
  await page.route('**/api/v1/children/*/documents', (rota) => rota.abort('internetdisconnected'))
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'O envio não terminou' })).toBeVisible()
  await expect(page.getByText(FALHA_JA_CHEGOU)).toBeVisible()
  if (noTelefone()) await capturar(page, '10-enviar', 'sem-rede')
  await page.unroute('**/api/v1/children/*/documents')
  // O navegador escreve a queda no console; aqui ela é de propósito.
  errosDaPagina.splice(0, errosDaPagina.length, ...errosDaPagina.filter((e) => !/net::ERR_INTERNET_DISCONNECTED/.test(e)))

  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(page).toHaveURL(/\/laudo\//, { timeout: 15_000 })
})

const FALHA_JA_CHEGOU = 'Se o documento já aparecer na linha do tempo, ele chegou: não envie de novo.'

test('lido sem nenhuma dúvida: entra conferido, sem toque, com o fecho', async ({ page }) => {
  await abrirOEnvio(page)
  // O laudo da Lumeral: o servidor falso reconhece "laudo02" e segue o cenário sem dúvida.
  await page.locator('input[type=file]').setInputFiles({
    name: 'laudo-lumeral-2024-08.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from(pdfDeExemplo([readFileSync(path.join(ACERVO, 'laudo02-p1.png'))], 'Laudo Lumeral laudo02, documento ficticio')),
  })
  await page.getByRole('button', { name: 'Enviar', exact: true }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Lendo o documento' })).toBeVisible({ timeout: 15_000 })
  await avancarRelogio(10_000)
  await expect(page.getByRole('heading', { level: 2, name: 'Nenhum valor em dúvida' })).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('14 valores lidos sem dúvida')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Ver em Exames' })).toBeVisible()
  await capturar(page, '10-enviar', 'lido')
})

test('a rede cai ao guardar: a conferência continua, o digitado fica no campo, e tentar de novo guarda uma vez só', async ({ page, errosDaPagina }) => {
  // Conta os pedidos de decisão que chegaram ao servidor falso (os derrubados pela queda não chegam).
  let chegaram = 0
  page.on('requestfinished', (pedido) => {
    if (pedido.method() === 'POST' && /\/api\/v1\/readings\/[^/]+\/decision$/.test(pedido.url())) chegaram += 1
  })
  await abrirOLaudo(page, 'cena')
  await expect(page.getByRole('heading', { level: 2, name: '2 valores para conferir' })).toBeVisible()
  await esperarOPapel(page)
  // A queda de verdade: todo pedido ao back falha, a decisão e também a nova busca das leituras que vem depois dela.
  await page.route('**/api/v1/**', (rota) => rota.abort('internetdisconnected'))
  await campoDoValor(page).fill('5,1')
  await campoDoValor(page).press('Enter')
  await expect(page.getByText('Não deu para saber se foi guardado.')).toBeVisible()
  // A tela não troca a conferência por "Não deu para abrir o laudo": a busca que falhou vira aviso no alto.
  await expect(page.getByText('Não deu para atualizar o laudo.')).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: '2 valores para conferir' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Não deu para abrir o laudo' })).toHaveCount(0)
  await expect(campoDoValor(page)).toHaveValue('5,1')
  await expect(confirmarLaudo(page)).toHaveAttribute('aria-disabled', 'true')
  await expect(page.getByRole('button', { name: 'Tentar de novo' })).toBeVisible()
  await capturar(page, '20-conferir', 'erro')
  expect(chegaram).toBe(0)
  await page.unroute('**/api/v1/**')
  esquecerAsQuedas(errosDaPagina)

  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(decidido(page, /^Hemoglobina glicada: 5,1\s%\.?$/)).toHaveCount(1)
  await expect(page.getByText('Não deu para atualizar o laudo.')).toBeHidden()
  await expect(page.getByText(/Falta 1 decisão/).first()).toBeVisible()
  // Uma decisão só chegou ao servidor: a que a pessoa repetiu.
  await expect.poll(() => chegaram).toBe(1)
  await page.reload()
  await expect(decidido(page, /^Hemoglobina glicada: 5,1\s%\.?$/)).toHaveCount(1)
  await expect(page.getByText(/Falta 1 decisão/).first()).toBeVisible()
  expect(chegaram).toBe(1)
})

test('"Confirmar laudo" espera a decisão chegar ao back: "Mudar" e Enter, e logo confirmar', async ({ page }) => {
  await abrirOLaudo(page, 'cena')
  await decidirACena(page)

  // A mudança fica presa no caminho até o roteiro soltar.
  const caminho = trava()
  await page.route('**/api/v1/readings/*/decision', async (rota) => {
    await caminho.esperar
    await rota.continue()
  })
  await page.getByRole('button', { name: 'Mudar o valor de Hemoglobina glicada (HbA1c)' }).click()
  await campoDoValor(page).fill('5,2')
  await campoDoValor(page).press('Enter')
  await expect(confirmarLaudo(page)).toHaveAttribute('aria-disabled', 'true')
  await expect(page.getByText('Guardando a decisão').first()).toBeVisible()
  // O toque em "Confirmar laudo" com a decisão no caminho não confirma nada. O botão está desligado (aria-disabled), e o
  // Playwright não clica em botão desligado: o clique é forçado, como o de quem toca mesmo assim.
  await confirmarLaudo(page).click({ force: true })
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo conferido' })).toHaveCount(0)

  caminho.soltar()
  await expect(confirmarLaudo(page)).not.toHaveAttribute('aria-disabled', 'true')
  await expect(decidido(page, /^Hemoglobina glicada: 5,2\s%\.?$/)).toBeVisible()
  await page.unroute('**/api/v1/readings/*/decision')
  await confirmarLaudo(page).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo conferido' })).toBeVisible()
})

test('a decisão que falha: "Confirmar laudo" diz por que não liga, e cancelar volta ao que o back tem', async ({ page, errosDaPagina }) => {
  await abrirOLaudo(page, 'cena')
  await decidirACena(page)

  await page.route('**/api/v1/readings/*/decision', (rota) => rota.abort('internetdisconnected'))
  await page.getByRole('button', { name: 'Mudar o valor de Hemoglobina glicada (HbA1c)' }).click()
  await campoDoValor(page).fill('5,2')
  await campoDoValor(page).press('Enter')
  await expect(page.getByText('Não deu para saber se foi guardado.')).toBeVisible()
  await expect(campoDoValor(page)).toHaveValue('5,2')
  await expect(confirmarLaudo(page)).toHaveAttribute('aria-disabled', 'true')
  await expect(page.getByText('Não foi guardado: Hemoglobina glicada').first()).toBeVisible()
  await confirmarLaudo(page).click({ force: true })
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo conferido' })).toHaveCount(0)
  await page.unroute('**/api/v1/readings/*/decision')
  esquecerAsQuedas(errosDaPagina)

  // Cancelar: o valor volta ao que o back guardou (5,1), e o botão liga.
  await page.getByRole('button', { name: 'Cancelar' }).click()
  await expect(decidido(page, /^Hemoglobina glicada: 5,1\s%\.?$/)).toBeVisible()
  await expect(page.getByText('Não foi guardado: Hemoglobina glicada')).toHaveCount(0)
  await expect(confirmarLaudo(page)).not.toHaveAttribute('aria-disabled', 'true')
})

test('valor lido sem dúvida que falha ao mudar: o editor fica com o erro, e fechar a página não esconde a falha', async ({ page, errosDaPagina }) => {
  test.skip(noTelefone(), 'A lista dos valores lidos sem dúvida é a mesma peça nos dois tamanhos; basta um')
  await abrirOLaudo(page, 'cena')
  await decidirACena(page)
  await page.getByRole('button', { name: 'Ver os 15 valores lidos sem dúvida da página 1' }).click()
  await page.getByRole('button', { name: /^Colesterol total, 156/ }).click()
  await expect(page.getByRole('heading', { name: 'Mudar Colesterol total' })).toBeVisible()

  await page.route('**/api/v1/readings/*/decision', (rota) => rota.abort('internetdisconnected'))
  await campoDoValor(page).fill('165')
  await campoDoValor(page).press('Enter')
  await expect(page.getByText('Não deu para saber se foi guardado.')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Mudar Colesterol total' })).toBeVisible()
  await expect(campoDoValor(page)).toHaveValue('165')
  await expect(page.getByText('Não foi guardado: Colesterol total').first()).toBeVisible()
  await page.unroute('**/api/v1/readings/*/decision')
  esquecerAsQuedas(errosDaPagina)

  // "Fechar" a página: a falha continua dita na linha da página e ao lado do botão, que segue desligado.
  await page.getByRole('button', { name: /^Fechar os valores lidos sem dúvida/ }).click()
  await expect(page.getByText('Não foi guardado: Colesterol total.')).toBeVisible()
  await expect(confirmarLaudo(page)).toHaveAttribute('aria-disabled', 'true')
  await page.getByRole('button', { name: 'Ver os 15 valores lidos sem dúvida da página 1' }).click()
  await page.getByRole('button', { name: /^Colesterol total, .*, não guardado\. Mudar$/ }).click()
  await campoDoValor(page).fill('165')
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(page.getByRole('heading', { name: 'Mudar Colesterol total' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Colesterol total, 165/ })).toBeFocused()
  await expect(confirmarLaudo(page)).not.toHaveAttribute('aria-disabled', 'true')
})

test('o editor de um valor lido sem dúvida aberto trava "Confirmar laudo" até guardar, cancelar ou fechar', async ({ page }) => {
  test.skip(noTelefone(), 'A lista dos valores lidos sem dúvida é a mesma peça nos dois tamanhos; basta um')
  await abrirOLaudo(page, 'cena')
  await decidirACena(page)
  await page.getByRole('button', { name: 'Ver os 15 valores lidos sem dúvida da página 1' }).click()
  await page.getByRole('button', { name: /^Colesterol total, 156/ }).click()
  await campoDoValor(page).fill('165')
  await expect(confirmarLaudo(page)).toHaveAttribute('aria-disabled', 'true')
  await expect(page.getByText('Guarde ou cancele a mudança').first()).toBeVisible()
  // O toque em "Confirmar laudo" desligado não confirma (o clique é forçado: o Playwright não clica em desligado).
  await confirmarLaudo(page).click({ force: true })
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo conferido' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Cancelar' }).click()
  await expect(confirmarLaudo(page)).not.toHaveAttribute('aria-disabled', 'true')
  // Fechar a lista com o editor aberto também solta, e o 165 não foi guardado.
  await page.getByRole('button', { name: /^Colesterol total, 156/ }).click()
  await campoDoValor(page).fill('165')
  await expect(confirmarLaudo(page)).toHaveAttribute('aria-disabled', 'true')
  await page.getByRole('button', { name: /^Fechar os valores lidos sem dúvida/ }).click()
  await expect(confirmarLaudo(page)).not.toHaveAttribute('aria-disabled', 'true')
})

test('o nome que não confere vem antes dos valores; "Não descartar" volta, e continuar libera o laudo', async ({ page }) => {
  await abrirOLaudo(page, 'nome-diferente')
  await expect(page.getByRole('heading', { level: 2, name: 'Este laudo é de Benício?' })).toBeVisible()
  await expect(page.getByText(/^Falta o nome/).first()).toBeVisible()
  await esperarOPapel(page)
  await capturar(page, '20-conferir', 'nome')
  await page.getByRole('button', { name: 'Descartar este laudo' }).click()
  await expect(page.getByRole('heading', { name: 'Descartar este laudo?' })).toBeVisible()
  await capturar(page, '20-conferir', 'descartar')
  await page.getByRole('button', { name: 'Não descartar' }).click()
  await page.getByRole('button', { name: 'É de Benício, continuar' }).click()
  await expect(confirmarLaudo(page)).not.toHaveAttribute('aria-disabled', 'true')
  await page.getByRole('button', { name: 'Descartar este laudo' }).waitFor({ state: 'detached' })
})

test('o laudo de outro nome é descartado: a frase fica no lugar, e ele sai da linha do tempo', async ({ page }) => {
  const documentId = await abrirOLaudo(page, 'nome-diferente')
  await expect(page.getByRole('heading', { level: 2, name: 'Este laudo é de Benício?' })).toBeVisible()
  await page.getByRole('button', { name: 'Descartar este laudo' }).click()
  await page.getByRole('button', { name: 'Descartar o laudo' }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo descartado' })).toBeVisible()
  await expect(page.getByRole('status').filter({ hasText: /O arquivo no seu (computador|telefone) continua com você\./ })).toBeVisible()
  await capturar(page, '20-conferir', 'descartado')
  // No computador o topo também tem "Voltar à linha do tempo": o da frase é o último.
  await page.getByRole('link', { name: 'Voltar à linha do tempo', exact: true }).last().click()
  await expect(page).toHaveURL(new RegExp(`/c/${FILHO}$`))
  // O endereço do laudo descartado não abre mais.
  await page.goto(`/c/${FILHO}/laudo/${documentId}?parado=1`)
  await expect(page.getByRole('heading', { name: 'Não encontramos esta página' })).toBeVisible()
})

test('descartar num back sem a rota: a frase diz que não dá por aqui, e a conferência continua', async ({ page }) => {
  await abrirOLaudo(page, 'nome-diferente')
  await expect(page.getByRole('heading', { level: 2, name: 'Este laudo é de Benício?' })).toBeVisible()
  // O back da demonstração não tem POST /documents/{id}/discard.
  await page.route('**/api/v1/documents/*/discard', (rota) =>
    rota.fulfill({ status: 405, contentType: 'application/problem+json', body: JSON.stringify({ title: 'Method Not Allowed', status: 405 }) }),
  )
  await page.getByRole('button', { name: 'Descartar este laudo' }).click()
  await page.getByRole('button', { name: 'Descartar o laudo' }).click()
  await expect(page.getByText('Este laudo não pode ser descartado por aqui.')).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: 'Este laudo é de Benício?' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Não deu para abrir o laudo' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Descartar o laudo' })).toHaveAttribute('aria-disabled', 'true')
  await page.getByRole('button', { name: 'Não descartar' }).click()
  await page.getByRole('button', { name: 'É de Benício, continuar' }).click()
  await expect(confirmarLaudo(page)).not.toHaveAttribute('aria-disabled', 'true')
})

test('sem a data da coleta: a data é uma decisão, e vai junto com "Confirmar laudo"', async ({ page }) => {
  await abrirOLaudo(page, 'sem-data')
  await expect(page.getByRole('heading', { level: 2, name: /Falta a data da coleta|Nenhum valor em dúvida/ })).toBeVisible()
  const data = page.getByRole('textbox', { name: 'Data que está no laudo' })
  await expect(data).toBeVisible()
  await esperarOPapel(page)
  await capturar(page, '20-conferir', 'sem-data')
  await data.fill('12082099')
  await data.press('Enter')
  await expect(page.getByText('A data vai até hoje. Confira o ano.')).toBeVisible()
  await data.fill('12082024')
  await data.press('Enter')
  await expect(page.getByText('Data da coleta: 12/08/2024.')).toBeVisible()
  await confirmarLaudo(page).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo conferido' })).toBeVisible()
  // A data que ficou é a que a pessoa escreveu.
  await expect(page.getByText(/Coleta em 12\/08\/2024\./)).toBeVisible()
})

test('unidade diferente: digita como está no papel e vê como será guardado', async ({ page }) => {
  await abrirOLaudo(page, 'unidade')
  await campoDoValor(page).fill('323')
  await expect(page.getByText(/Será guardado como\s*323\.000\s\/mm³/)).toBeVisible()
  await esperarOPapel(page)
  await capturar(page, '20-conferir', 'unidade')
  await campoDoValor(page).press('Enter')
  await expect(decidido(page, /^Plaquetas: 323\.000\s\/mm³\.?$/)).toBeVisible()
})

test('"Mudar" num valor de milhar e Enter guardam o mesmo valor, sem a pergunta do ponto', async ({ page }) => {
  // As plaquetas impressas já em /mm³ (250.000), como alguns laboratórios escrevem: o campo abre sem ponto de milhar.
  await page.route('**/api/v1/documents/*/readings', async (rota) => {
    const resposta = await rota.fetch()
    const corpo = (await resposta.json()) as { paginas: { itens: Record<string, unknown>[] }[] }
    for (const pagina of corpo.paginas) {
      pagina.itens = pagina.itens.map((i) =>
        i.exameId === 'plaquetas'
          ? {
              ...i,
              impresso: { ...(i.impresso as Record<string, unknown>), valor: '250.000', unidade: '/mm³' },
              valor: 250_000,
              unidade: '/mm³',
              valorPadrao: 250_000,
              unidadePadrao: '/mm³',
              fatorDoPapel: 1,
            }
          : i,
      )
    }
    await rota.fulfill({ response: resposta, json: corpo })
  })
  const pedidos: unknown[] = []
  page.on('request', (pedido) => {
    if (pedido.method() === 'POST' && /\/api\/v1\/readings\/[^/]+\/decision$/.test(pedido.url())) pedidos.push(pedido.postDataJSON())
  })
  // Laudo 02 com os leucócitos em dúvida (o laudo sem dúvida entra conferido sozinho): as plaquetas ficam entre os lidos.
  await abrirOLaudo(page, 'sem-unidade')
  await page.getByRole('button', { name: /^Ver os \d+ valores lidos sem dúvida/ }).click()
  await page.getByRole('button', { name: /plaquetas, 250\.000/i }).click()
  await expect(campoDoValor(page)).toHaveValue('250000')
  await campoDoValor(page).press('Enter')
  await expect(page.getByRole('heading', { name: /^Mudar .*plaquetas/i })).toHaveCount(0)
  await expect(page.getByText('O ponto separa decimais ou milhares?')).toHaveCount(0)
  expect(pedidos).toHaveLength(1)
  expect(pedidos[0]).toMatchObject({ decisao: 'corrigido', valorCorrigido: 250_000, unidadeCorrigida: '/mm³' })
})

test('papel em outra unidade e sem a conversão (os backs de hoje): sem campo, a frase diz por quê, e guarda sem gráfico', async ({ page }) => {
  // O back da demonstração não manda a conta da unidade: as plaquetas do papel em x10³/µL, Exames em /mm³.
  const demonstracao = { lacunas: false, back: 'demonstracao' }
  await reiniciar(demonstracao)
  try {
    await abrirOLaudo(page, 'unidade')
    await expect(page.getByText(/O laudo traz este valor em x10³\/µL, e Exames guarda em \/mm³\. A conversão não é feita aqui\./)).toBeVisible()
    await expect(page.getByRole('textbox', { name: /^Valor/ })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Certo' })).toHaveCount(0)
    await page.getByRole('button', { name: 'Guardar sem gráfico' }).click()
    await expect(decidido(page, /plaquetas: guardado sem gráfico\.?$/i)).toBeVisible()
  } finally {
    await reiniciar()
  }
})

test('unidade diferente com a conta e ponto com três casas: "323.000" em x10³/µL pergunta, e cada leitura guarda a sua', async ({ page }) => {
  await abrirOLaudo(page, 'unidade')
  await campoDoValor(page).fill('323.000')
  await expect(page.getByText('O ponto pode separar decimais ou milhares: 323 ou 323000.')).toBeVisible()
  await campoDoValor(page).press('Enter')
  await expect(page.getByText('O ponto separa decimais ou milhares?')).toBeVisible()
  await expect(page.getByRole('button', { name: /^Guardar 323000\sx10³\/µL$/ })).toBeVisible()
  await page.getByRole('button', { name: /^Guardar 323\sx10³\/µL$/ }).click()
  await expect(decidido(page, /^Plaquetas: 323\.000\s\/mm³\.?$/)).toBeVisible()
})

test('a médica confere também o laudo da família, e o valor que ela muda fica com o nome dela', async ({ page }) => {
  await abrirOLaudo(page, 'cena', 'familia', 'conferido', 'medica')
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo enviado pela família' })).toBeVisible()
  await expect(page.getByText(/A família corrigiu: o leitor tinha lido 51\s%/)).toBeVisible()
  await esperarOPapel(page)
  await capturar(page, '20-conferir', 'familia')

  await page.getByRole('button', { name: 'Mudar o valor de Hemoglobina glicada (HbA1c)' }).click()
  await expect(campoDoValor(page)).toHaveValue('5,1')
  await expect(page.getByRole('button', { name: 'Conferir também' })).toHaveAttribute('aria-disabled', 'true')
  await campoDoValor(page).fill('5,2')
  await campoDoValor(page).press('Enter')
  await expect(page.getByText(/Você mudou: o leitor tinha lido 51\s%/)).toBeVisible()
  await expect(decidido(page, /^Hemoglobina glicada: 5,2\s%\.?$/)).toBeVisible()

  await page.getByRole('button', { name: 'Conferir também' }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo conferido' })).toBeVisible()
  await expect(page.getByText('Você mudou 1 valor.')).toBeVisible()
  await expect(page.getByText(/Conferido pela família e por Dra\. Iolanda Ferraz Quintal\./)).toBeVisible()
  await capturar(page, '20-conferir', 'familia-conferido')
})

test('no telefone: tela cheia com o campo preso embaixo, e o que fica à vista com o teclado aberto', async ({ page }) => {
  test.skip(!noTelefone(), 'só no telefone')
  await abrirOLaudo(page, 'cena')
  await expect(campoDoValor(page)).toBeVisible()
  await campoDoValor(page).fill('5,1')
  await page.getByRole('button', { name: 'Tela cheia' }).click()
  const cheia = page.getByRole('dialog')
  await expect(cheia).toBeVisible()
  await expect(cheia.getByRole('textbox', { name: /^Valor que está no laudo/ })).toHaveValue('5,1')
  await capturar(page, '20-conferir', 'tela-cheia')
  await cheia.getByRole('button', { name: 'Voltar' }).click()

  // O teclado do telefone deixa uns 470 px: a tela mostra o papel, o lido, o campo e "Guardar".
  await page.setViewportSize({ width: 390, height: 470 })
  await campoDoValor(page).focus()
  await expect(page.getByRole('button', { name: 'Guardar', exact: true })).toBeInViewport()
  await capturar(page, '20-conferir', 'cena-teclado')
  await campoDoValor(page).press('Enter')
  await expect(decidido(page, /^Hemoglobina glicada: 5,1\s%\.?$/)).toBeVisible()
})
