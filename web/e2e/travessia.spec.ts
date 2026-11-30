// A travessia inteira, de ponta a ponta, no computador e no telefone, contra o servidor falso: a médica entra pela
// tela, escolhe o Benício na lista, vê na linha do tempo o laudo que espera por ela, confere os dois valores da cena
// do vídeo (o 51 % que é 5,1 e o GAMA GT guardado sem gráfico), confirma, vai a Exames, abre a hemoglobina glicada e
// vê o 5,1 de 19/03/2024, volta à linha do tempo e sai. Depois a mãe entra e vê o laudo que a médica enviou e
// conferiu; e a escola entra e não vê nada disso.
//
// Cada passo anda pelos links e botões da tela. Os únicos endereços abertos à mão são o do aplicativo, no começo de
// cada entrada, e o link que chega no e-mail (como a pessoa faria). O laudo da médica é preparado antes, pelo
// servidor falso, já lido, para a travessia começar na conferência.
//
// Com CAPTURAS_FINAIS=<pasta>, cada tela principal vira uma captura parada (<nome>-c.png ou -t.png), para olhar ao
// lado do quadro da maquete, e passa pelo axe.
import { mkdirSync } from 'node:fs'
import path from 'node:path'
import type { Page } from '@playwright/test'
import { criarLaudo, esperarAviso, reiniciar } from './apoio/duplo.ts'
import { CRIANCA, PESSOAS, codigoDoSms, type ChaveDaPessoa } from './apoio/entrar.ts'
import { expect, test } from './apoio/teste.ts'

const backReal = process.env.E2E_BACK_REAL === '1'
const CAPTURAS = process.env.CAPTURAS_FINAIS
const PALAVRAS_DE_SAUDE = /exame|laudo|valor|curva|gr[aá]fico|quelvara|hemoglobina|5,1/i

function noTelefone(): boolean {
  return test.info().project.name === 'telefone'
}

/** Uma tela principal: captura parada (com CAPTURAS_FINAIS) e o axe. */
async function telaPrincipal(page: Page, nome: string, axe: () => Promise<void>): Promise<void> {
  await axe()
  if (!CAPTURAS) return
  mkdirSync(CAPTURAS, { recursive: true })
  await page.evaluate(async () => {
    document.documentElement.classList.add('parado')
    await document.fonts.ready
  })
  await page.waitForTimeout(300)
  await page.screenshot({ path: path.join(CAPTURAS, `${nome}-${noTelefone() ? 't' : 'c'}.png`) })
}

/** Entra como faria a pessoa: abre o aplicativo, pede o link, abre o link do e-mail e digita o código do SMS. */
async function entrarPelaTela(page: Page, chave: ChaveDaPessoa, axe?: () => Promise<void>): Promise<void> {
  const { email, celular } = PESSOAS[chave]
  await page.goto('/')
  await expect(page).toHaveURL(/\/entrar$/)
  if (axe) await telaPrincipal(page, 'entrar', axe)
  const desde = new Date(Date.now() - 1000)
  await page.getByLabel('E-mail').fill(email)
  await page.getByLabel('Celular, com DDD').fill(celular)
  await page.getByRole('button', { name: 'Pedir o link' }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Abra o link no seu e-mail' })).toBeVisible()

  const link = /(https?:\/\/\S+#t=[A-Za-z0-9_-]+)/.exec((await esperarAviso(email, desde)).texto)?.[1]
  expect(link, 'o e-mail traz o link de entrada').toBeTruthy()
  await page.goto(link ?? '')
  const desdeOSms = new Date(Date.now() - 1000)
  await page.getByRole('button', { name: 'Entrar', exact: true }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Digite o código do SMS' })).toBeVisible()
  await page.getByRole('textbox', { name: 'Código' }).fill(await codigoDoSms(chave, desdeOSms))
  await page.getByRole('button', { name: 'Entrar', exact: true }).click()
}

/** Sai pela conta: no computador, "Sair" no alto; no telefone, "Conta" abre a folha com "Sair". */
async function sair(page: Page): Promise<void> {
  if (noTelefone()) {
    await page.getByRole('button', { name: 'Conta' }).click()
    await page.getByRole('dialog').getByRole('link', { name: /Sair/ }).click()
  } else {
    await page.getByRole('link', { name: 'Sair', exact: true }).click()
  }
  await expect(page).toHaveURL(/\/sair$/)
  await page.getByRole('button', { name: 'Sair', exact: true }).click()
  await expect(page).toHaveURL(/\/entrar$/)
}

/** Todo texto que a pessoa vê ou ouve: o visível, os rótulos para o leitor de tela e o título da página. */
async function textoDaTela(page: Page): Promise<string> {
  return page.evaluate(() => {
    const rotulos = Array.from(document.querySelectorAll('[aria-label], [title], [alt], [placeholder]')).map((no) =>
      ['aria-label', 'title', 'alt', 'placeholder'].map((a) => no.getAttribute(a) ?? '').join(' '),
    )
    return [document.title, document.body.innerText, ...rotulos].join('\n')
  })
}

test.beforeEach(async ({ page }) => {
  test.skip(backReal, 'Usa as contas, a caixa de saída e o laudo pronto do servidor falso')
  if (CAPTURAS) await page.emulateMedia({ reducedMotion: 'reduce' })
})

test('a médica confere a cena, vê o 5,1 em Exames; a mãe vê o laudo; a escola não vê nada disso', async ({ page, semProblemaDeAcessibilidade }) => {
  test.setTimeout(180_000)
  await reiniciar()
  const laudo = await criarLaudo({ cenario: 'cena', pessoa: 'medica', ate: 'lido' })
  const registro = page.locator(`#reg-${laudo.documentId}`)

  // A médica entra e escolhe o Benício na lista (quem tem laudo esperando vem primeiro).
  await entrarPelaTela(page, 'medica', semProblemaDeAcessibilidade)
  await expect(page).toHaveURL(/\/criancas$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Escolha a criança' })).toBeVisible()
  const benicio = page.getByRole('list', { name: 'Crianças' }).getByRole('link', { name: /Benício Pedrassi Ervedal/ })
  await expect(benicio).toContainText('2 laudos esperam você conferir')
  await telaPrincipal(page, 'criancas', semProblemaDeAcessibilidade)
  await benicio.click()

  // A linha do tempo: o laudo que ela enviou espera, aceso, com o único botão principal.
  await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Benício Pedrassi Ervedal/)
  await expect(page).toHaveTitle('Benício: Linha do tempo | Sanduleak')
  await expect(registro).toContainText('Aguardando confirmação')
  await expect(registro).toContainText('Laudo de exames, Laboratório Quelvara')
  await telaPrincipal(page, 'cheia', semProblemaDeAcessibilidade)
  await registro.getByRole('link', { name: 'Conferir 2 valores' }).click()

  // A conferência da cena: o 51 % em dúvida, a pessoa olha o papel e digita 5,1; o GAMA GT fica sem gráfico.
  await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}/laudo/${laudo.documentId}$`))
  // A conferência aberta troca o título da rota ("Laudo") pelo da tarefa.
  await expect(page).toHaveTitle('Benício: Conferir laudo | Sanduleak')
  const campo = page.getByRole('textbox', { name: /^Valor que está no laudo/ }).first()
  await expect(campo).toBeVisible()
  await expect(page.getByText('51 %', { exact: true })).toBeVisible()
  const confirmar = page.getByRole('button', { name: /^Confirmar laudo/ })
  await expect(confirmar).toHaveAttribute('aria-disabled', 'true')
  await telaPrincipal(page, 'cena', semProblemaDeAcessibilidade)
  await campo.fill('5,1')
  await campo.press('Enter')
  await expect(page.locator('strong').filter({ hasText: /^Hemoglobina glicada: 5,1\s%\.?$/ })).toBeVisible()
  await page.getByRole('button', { name: 'Guardar sem gráfico' }).click()
  await expect(confirmar).not.toHaveAttribute('aria-disabled', 'true')
  await confirmar.click()

  // Confirmado: os valores entram em Exames.
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo conferido' })).toBeVisible()
  await expect(page.getByText('22 valores conferidos estão em Exames.')).toBeVisible()
  await telaPrincipal(page, 'confirmado', semProblemaDeAcessibilidade)
  await page.getByRole('link', { name: 'Ver em Exames' }).click()

  // Exames: a hemoglobina glicada abre o gráfico, com o 5,1 de 19/03/2024.
  await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}/exames$`))
  await expect(page).toHaveTitle('Benício: Exames | Sanduleak')
  await telaPrincipal(page, 'lista', semProblemaDeAcessibilidade)
  await page.getByRole('link', { name: 'Hemoglobina glicada (HbA1c)', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}/exames/hemoglobina_glicada$`))
  if (noTelefone()) {
    await expect(page.getByRole('button', { name: /19\/03\/2024 5,1 %/ })).toBeVisible()
  } else {
    await expect(page.getByRole('row', { name: /19\/03\/2024/ })).toContainText('5,1')
  }
  await telaPrincipal(page, 'curva', semProblemaDeAcessibilidade)

  // De volta à linha do tempo pela navegação: o laudo da médica agora está conferido.
  await page.getByRole('link', { name: 'Linha do tempo', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
  await expect(registro).toContainText('Conferido')
  await expect(registro).not.toContainText('Aguardando confirmação')
  await sair(page)

  // Nada da médica ficou na aba nem no navegador: só o identificador do aparelho (e o instante do último uso, que
  // a médica nem usa) e, no armazenamento da aba, as posições de rolagem do roteador.
  const guardado = await page.evaluate(() => Object.keys(localStorage))
  expect(guardado.filter((chave) => !['sdlk_aparelho', 'sdlk_ultimo_uso'].includes(chave))).toEqual([])
  const daAba = await page.evaluate(() => Object.keys(sessionStorage))
  expect(daAba.filter((chave) => chave !== 'react-router-scroll-positions')).toEqual([])

  // A mãe entra (uma criança só: cai direto na linha do tempo) e vê o laudo que a médica enviou e conferiu. Na mesma
  // aba, nenhuma criança que só a médica acompanha aparece.
  await entrarPelaTela(page, 'familia')
  await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
  await expect(page.getByText(/Leocádia|Cassiana/)).toHaveCount(0)
  await expect(registro).toContainText('Laudo de exames, Laboratório Quelvara')
  await expect(registro).toContainText('Dra. Iolanda Ferraz Quintal')
  await expect(registro).toContainText('Conferido')
  await registro.getByRole('link', { name: 'Laudo de exames, Laboratório Quelvara' }).click()
  await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}/registro/${laudo.documentId}$`))
  await expect(page.getByRole('img', { name: /página 1, como foi guardado/ })).toBeVisible()
  await semProblemaDeAcessibilidade()
  await page.getByRole('link', { name: noTelefone() ? 'Voltar' : 'Voltar à linha do tempo', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
  await sair(page)

  // A escola entra e cai na tela dela: o cartão, os avisos e as observações, e nada de laudo, exame ou valor.
  await entrarPelaTela(page, 'escola')
  await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}/escola$`))
  await expect(page.getByRole('article', { name: 'Sobre a criança' })).toBeVisible()
  await expect(page).toHaveTitle('Página da escola | Sanduleak')
  await expect(page.getByRole('navigation', { name: 'Seções' })).toHaveCount(0)
  await expect(page.locator(`#reg-${laudo.documentId}`)).toHaveCount(0)
  const texto = await textoDaTela(page)
  expect(texto.match(PALAVRAS_DE_SAUDE)?.[0] ?? null, 'palavra de saúde na tela da escola').toBeNull()
  expect(texto).not.toContain('Iolanda')
  await telaPrincipal(page, 'inicio', semProblemaDeAcessibilidade)
  await sair(page)
})
