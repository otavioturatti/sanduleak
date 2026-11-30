// O mínimo: o front abre limpo. Sem conta aberta, "/" leva à lista de crianças, que leva a /entrar; a tela de
// entrada mostra o nome do produto no título da folha e no da aba, e o aviso de dado fictício, sem erro, sem pedido
// para fora e sem problema de acessibilidade. No navegador, nada além do que o front pode guardar (o identificador
// do aparelho, o instante do último uso e as posições de rolagem do roteador). Vale também como teste das guardas
// de apoio/teste.ts.
import { NOME_DO_PRODUTO } from '../src/config.ts'
import { expect, test } from './apoio/teste.ts'

test('o front abre limpo', async ({ page, semProblemaDeAcessibilidade }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/entrar$/)
  await expect(page.getByRole('heading', { level: 1, name: `Entrar no ${NOME_DO_PRODUTO}` })).toBeVisible()
  await expect(page.getByText('Só dado fictício')).toBeVisible()
  await expect(page).toHaveTitle(`Entrar | ${NOME_DO_PRODUTO}`)
  const guardado = await page.evaluate(() => Object.keys(localStorage))
  expect(guardado.filter((chave) => !['sdlk_aparelho', 'sdlk_ultimo_uso'].includes(chave))).toEqual([])
  // No armazenamento da aba, só as posições de rolagem do roteador (por chave de navegação, sem dado de ninguém).
  const daAba = await page.evaluate(() => Object.keys(sessionStorage))
  expect(daAba.filter((chave) => chave !== 'react-router-scroll-positions')).toEqual([])
  await semProblemaDeAcessibilidade()
})
