// A cena do vídeo nos dois backs que existem hoje, imitados pelo servidor falso: o da dev (d4f1cdb, modo `dev`) e o da
// demonstração do time (origin/arthur-correcoes-back, modo `demonstracao`). No computador, a médica envia o PDF, vê o
// papel na leitura e na conferência, corrige 51 para 5,1, guarda o GAMA GT sem gráfico e confirma. Nenhum dos dois
// manda a conta da unidade nem tem a rota de confirmar o laudo inteiro: a tela confirma página a página.
import { readFileSync } from 'node:fs'
import path from 'node:path'
import type { Page } from '@playwright/test'
import { pdfDeExemplo } from '../src/telas/enviar/pdfDeExemplo.ts'
import { avancarRelogio, reiniciar } from './apoio/duplo.ts'
import { CRIANCA, entrarComo } from './apoio/entrar.ts'
import { expect, test } from './apoio/teste.ts'

const ACERVO = path.join(import.meta.dirname, '..', 'duplo', 'acervo')
const backReal = process.env.E2E_BACK_REAL === '1'

test.beforeEach(() => {
  test.skip(backReal, 'Usa as rotas de controle do servidor falso (reiniciar no modo de cada back e o relógio da leitura)')
  test.skip(test.info().project.name === 'telefone', 'A cena com a médica enviando, no computador')
})

/** Espera a página do laudo no visor, com a imagem decodificada. */
async function esperarOPapel(page: Page): Promise<void> {
  const papel = page.getByRole('img', { name: /^Página \d/ }).first()
  await expect(papel).toBeVisible()
  await papel.evaluate((imagem) => (imagem as HTMLImageElement).decode().catch(() => undefined))
}

const BACKS = [
  ['dev', 'da dev'],
  ['demonstracao', 'da demonstração'],
] as const

for (const [back, nome] of BACKS) {
  test(`a cena no back ${nome}: o papel na leitura e na conferência, 51 corrigido para 5,1, e o laudo confirmado`, async ({ page }) => {
    test.setTimeout(120_000)
    // Não é objeto literal: o apoio ainda não declara o modo do back (duplo/LEIA.md, "back").
    const modo = { lacunas: false, back }
    await reiniciar(modo)
    try {
      await entrarComo(page, 'medica', `/c/${CRIANCA.childId}/enviar?parado=1`)
      const paginas = ['laudo01-p1.png', 'laudo01-p2.png'].map((arquivo) => readFileSync(path.join(ACERVO, arquivo)))
      await page.locator('input[type=file]').setInputFiles({
        name: 'laudo-quelvara-2024-03.pdf',
        mimeType: 'application/pdf',
        buffer: Buffer.from(pdfDeExemplo(paginas, 'Laudo Quelvara laudo01, documento ficticio')),
      })
      await page.getByRole('button', { name: 'Enviar', exact: true }).click()
      await expect(page).toHaveURL(/\/laudo\//, { timeout: 15_000 })

      // A leitura: o papel aparece enquanto o leitor lê.
      await avancarRelogio(9_500)
      await expect(page.getByRole('heading', { name: 'Lendo a página 2 de 2' })).toBeVisible({ timeout: 15_000 })
      await esperarOPapel(page)
      await avancarRelogio(5_000)

      // A conferência: o papel, o 51 barrado e o campo para corrigir.
      await expect(page.getByRole('heading', { level: 2, name: '2 valores para conferir' })).toBeVisible({ timeout: 15_000 })
      await esperarOPapel(page)
      const campo = page.getByRole('textbox', { name: /^Valor que está no laudo/ }).first()
      await campo.fill('5,1')
      await campo.press('Enter')
      await expect(page.locator('strong').filter({ hasText: /^Hemoglobina glicada: 5,1\s%\.?$/ })).toBeVisible()
      await page.getByRole('button', { name: 'Guardar sem gráfico' }).click()
      await expect(page.locator('strong').filter({ hasText: /^GAMA GT: guardado sem gráfico\.?$/ })).toBeVisible()

      const confirmar = page.getByRole('button', { name: /^Confirmar laudo/ })
      await expect(confirmar).not.toHaveAttribute('aria-disabled', 'true')
      await confirmar.click()
      await expect(page.getByRole('heading', { level: 2, name: 'Laudo conferido' })).toBeVisible()
    } finally {
      await reiniciar()
    }
  })
}
