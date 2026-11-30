// A cena do vídeo de divulgação (uns 9 segundos), de ponta a ponta, no computador e no telefone: o laudo lido, o 51 %
// barrado com o campo vazio, a pessoa digita 5,1, guarda, decide o GAMA GT, confirma, e o fio puxa a pipa.
// Roda com o movimento ligado (sem ?parado=1), como a cena vai ser gravada. Com CAPTURAS_DO_FLUXO no ambiente, cada
// quadro vira uma captura em <CAPTURAS_DO_FLUXO>/cena/<nn>-<quadro>-c.png ou -t.png.
import { mkdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import type { Page } from '@playwright/test'
import { pdfDeExemplo } from '../src/telas/enviar/pdfDeExemplo.ts'
import { avancarRelogio, reiniciar } from './apoio/duplo.ts'
import { CRIANCA, entrarComo } from './apoio/entrar.ts'
import { expect, test } from './apoio/teste.ts'

const ACERVO = path.join(import.meta.dirname, '..', 'duplo', 'acervo')
const CAPTURAS = process.env.CAPTURAS_DO_FLUXO
const backReal = process.env.E2E_BACK_REAL === '1'

test.beforeEach(() => {
  test.skip(backReal, 'Usa as rotas de controle do servidor falso (reiniciar e o relógio da leitura)')
})

function noTelefone(): boolean {
  return test.info().project.name === 'telefone'
}

async function quadro(page: Page, nome: string): Promise<void> {
  if (!CAPTURAS) return
  const destino = path.join(CAPTURAS, 'cena')
  mkdirSync(destino, { recursive: true })
  await page.screenshot({ path: path.join(destino, `${nome}-${noTelefone() ? 't' : 'c'}.png`) })
}

test('a cena do vídeo: laudo lido, valor barrado, a pessoa corrige, confirma e o fio puxa a pipa', async ({ page }) => {
  test.setTimeout(120_000)
  await reiniciar()
  await entrarComo(page, noTelefone() ? 'familia' : 'medica', `/c/${CRIANCA.childId}/enviar`)
  const paginas = ['laudo01-p1.png', 'laudo01-p2.png'].map((nome) => readFileSync(path.join(ACERVO, nome)))
  await page.locator('input[type=file]').setInputFiles({
    name: 'laudo-quelvara-2024-03.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from(pdfDeExemplo(paginas, 'Laudo Quelvara laudo01, documento ficticio')),
  })
  await page.getByRole('button', { name: 'Enviar', exact: true }).click()
  await expect(page).toHaveURL(/\/laudo\//, { timeout: 15_000 })

  // A leitura: a página 2 sendo lida, o fio sendo fiado até ela.
  await avancarRelogio(9_500)
  await expect(page.getByRole('heading', { name: 'Lendo a página 2 de 2' })).toBeVisible({ timeout: 15_000 })
  await page.waitForTimeout(1_200)
  await quadro(page, '01-lendo')
  await avancarRelogio(5_000)

  // O laudo lido: o 51 % barrado, o campo vazio e "Confirmar laudo" desligado.
  const campo = page.getByRole('textbox', { name: /^Valor que está no laudo/ }).first()
  await expect(campo).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('51 %', { exact: true })).toBeVisible()
  await page.waitForTimeout(2_400)
  await quadro(page, '02-lido-campo-vazio')

  // A pessoa olha o papel e digita o que está nele.
  await campo.click()
  await page.keyboard.type('5,1', { delay: 140 })
  await quadro(page, '03-digitou-5,1')
  await page.keyboard.press('Enter')
  await expect(page.locator('strong').filter({ hasText: /^Hemoglobina glicada: 5,1\s%\.?$/ })).toBeVisible()
  // Quem usa leitor de tela ouve que guardou (o foco já foi para o valor seguinte).
  await expect(page.getByRole('status').filter({ hasText: /^Hemoglobina glicada: 5,1\s%\sguardado\. Falta 1 decisão\.$/ })).toHaveCount(1)
  await page.waitForTimeout(400)
  await quadro(page, '04-guardou')

  await page.getByRole('button', { name: 'Guardar sem gráfico' }).click()
  const confirmar = page.getByRole('button', { name: /^Confirmar laudo/ })
  // "Confirmar laudo" liga quando o back aceitou as duas decisões, não antes.
  await expect(confirmar).not.toHaveAttribute('aria-disabled', 'true')
  await expect(page.getByRole('status').filter({ hasText: /^GAMA GT: guardado sem gráfico\.$/ })).toHaveCount(1)
  await page.waitForTimeout(400)
  await quadro(page, '05-pronto-para-confirmar')

  // Confirma: o fio chega ao fim, o ponto fecha e a pipa sobe e volta.
  await confirmar.click()
  await expect(page.getByRole('heading', { level: 2, name: 'Laudo conferido' })).toBeVisible()
  await page.waitForTimeout(950)
  await quadro(page, '06-fecho-pipa-puxada')
  await page.waitForTimeout(900)
  await quadro(page, '07-laudo-conferido')
  await expect(page.getByText('22 valores conferidos estão em Exames.')).toBeVisible()
})
