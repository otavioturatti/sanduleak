// A cadeia inteira sem tela: navegador, proxy do Vite, back (o duplo, ou o real com E2E_BACK_REAL=1).
// Confere o que só aparece de ponta a ponta: mesma origem, cookie HttpOnly guardado pelo navegador,
// checagem de origem nos pedidos que mudam dado, e a entrada por link com código de aparelho novo.
// Usa a mesma porta HTTP do front (src/api), para testar o código que as telas vão usar.
import type { Page } from '@playwright/test'
import { PESSOAS } from '../duplo/cenarios.ts'
import { codigoDoAviso, esperarAviso, reiniciar, tokenDoLink } from './apoio/duplo.ts'
import { expect, test } from './apoio/teste.ts'

const backReal = process.env.E2E_BACK_REAL === '1'

test('sem sessão o back responde 401 pela mesma origem', async ({ page }) => {
  await page.goto('/')
  const status = await page.evaluate(async () => (await fetch('/api/v1/me/children')).status)
  expect(status).toBe(401)
})

test('pedido que muda dado passa na checagem de origem do back', async ({ page }) => {
  await page.goto('/')
  // E-mail e celular fictícios de domínio reservado: o back responde 202 exista ou não a conta.
  const status = await page.evaluate(
    async () =>
      (
        await fetch('/api/v1/auth/link', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: 'ninguem@exemplo.invalid', celular: '+5500000000099' }),
        })
      ).status,
  )
  expect(status).toBe(202)
})

/** Pede o link da família e devolve o token que chegou na caixa de saída do duplo. */
async function tokenDaFamilia(page: Page): Promise<string> {
  const familia = PESSOAS.familia
  const desde = new Date(Date.now() - 1000)
  const pedido = await page.evaluate(
    async ({ email, celular }) =>
      (
        await fetch('/api/v1/auth/link', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, celular }),
        })
      ).status,
    { email: familia.email, celular: familia.celular },
  )
  expect(pedido).toBe(202)
  return tokenDoLink((await esperarAviso(familia.email, desde)).texto)
}

test('em computador compartilhado a sessão dura 4 horas (desde d4f1cdb)', async ({ page }) => {
  test.skip(backReal, 'Usa as rotas de controle do duplo')
  await reiniciar({ estado: 'base' })
  await page.goto('/')
  const token = await tokenDaFamilia(page)
  const status = await page.evaluate(
    async ({ token, aparelho }) =>
      (
        await fetch('/api/v1/auth/link/confirm', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ token, deviceId: aparelho, dispositivoCompartilhado: true }),
        })
      ).status,
    { token, aparelho: PESSOAS.familia.aparelhoConfiavel },
  )
  expect(status).toBe(204)
  const cookie = (await page.context().cookies()).find((c) => c.name === 'sdlk_sessao')
  const horas = ((cookie?.expires ?? 0) * 1000 - Date.now()) / 3_600_000
  expect(horas).toBeGreaterThan(3.9)
  expect(horas).toBeLessThan(4.1)
})

test('a família entra por link e código e vê a criança', async ({ page }) => {
  test.skip(backReal, 'Usa as rotas de controle do duplo')
  await reiniciar({ estado: 'base' })
  const familia = PESSOAS.familia
  await page.goto('/')

  const desde = new Date(Date.now() - 1000)
  const pedido = await page.evaluate(
    async ({ email, celular }) =>
      (
        await fetch('/api/v1/auth/link', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, celular }),
        })
      ).status,
    { email: familia.email, celular: familia.celular },
  )
  expect(pedido).toBe(202)
  const token = tokenDoLink((await esperarAviso(familia.email, desde)).texto)

  // Aparelho novo: o back pede o código que vai por SMS.
  const aparelho = 'aparelho-e2e-novo'
  const confirmar = await page.evaluate(
    async ({ token, aparelho }) => {
      const r = await fetch('/api/v1/auth/link/confirm', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token, deviceId: aparelho }),
      })
      return { status: r.status, corpo: await r.json() }
    },
    { token, aparelho },
  )
  expect(confirmar).toEqual({ status: 202, corpo: { precisaCodigo: true, canal: 'sms' } })

  const codigo = codigoDoAviso((await esperarAviso(familia.celular, desde)).texto)
  const fechar = await page.evaluate(
    async ({ token, aparelho, codigo }) =>
      (
        await fetch('/api/v1/auth/device/confirm', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ token, deviceId: aparelho, codigo }),
        })
      ).status,
    { token, aparelho, codigo },
  )
  expect(fechar).toBe(204)

  // O cookie de sessão é HttpOnly: o script da página não enxerga, mas o navegador manda.
  expect(await page.evaluate(() => document.cookie)).not.toContain('sdlk_sessao')
  const cookie = (await page.context().cookies()).find((c) => c.name === 'sdlk_sessao')
  expect(cookie?.httpOnly).toBe(true)
  expect(cookie?.sameSite).toBe('Strict')

  const criancas = await page.evaluate(async () => {
    const r = await fetch('/api/v1/me/children')
    return { status: r.status, corpo: (await r.json()) as { items: { perfil: string | null }[] } }
  })
  expect(criancas.status).toBe(200)
  expect(criancas.corpo.items.map((c) => c.perfil)).toContain('responsavel')
})
