// A tela da escola de ponta a ponta (maquetes/50-escola.html), contra o servidor falso, no computador e no telefone.
// Quem usa: a professora da Escola Girassol de Exemplo. A regra que não pode falhar: a escola nunca vê exame,
// laudo, valor, curva nem gráfico, e nenhum texto insinua que existam. Só dado fictício.
import type { Locator, Page } from '@playwright/test'
import { reiniciar } from './apoio/duplo.ts'
import { CRIANCA, IDS_DO_ESTADO_BASE, PESSOAS, entrarComo } from './apoio/entrar.ts'
import { expect, test } from './apoio/teste.ts'

const backReal = process.env.E2E_BACK_REAL === '1'
const CASA = `/c/${CRIANCA.childId}`
const ESCOLA = `${CASA}/escola`
const OBSERVACAO = `${ESCOLA}/observacao`
const QUE_NAO_EXISTE = '01926a00-0000-7000-8000-0000000000ff'
const PROIBIDAS = /exame|laudo|valor|curva|gr[aá]fico/i
const ROTA_DA_ESCOLA = '**/api/v1/children/*/school'
const ROTA_DA_OBSERVACAO = '**/api/v1/children/*/observations'
/** Leituras de saúde: a escola nunca pede nenhuma, nem digitando o endereço de uma tela de saúde. */
const LEITURA_DE_SAUDE = /^\/api\/v1\/(documents|readings)\/|^\/api\/v1\/children\/[^/]+\/(documents|exams|timeline|about)(\/|$)/
/**
 * O que o front pode deixar no navegador: o identificador do aparelho e o instante do último uso; no armazenamento da
 * aba, só as posições de rolagem do roteador (por chave de navegação). Nada da criança.
 */
const NO_NAVEGADOR = ['sdlk_aparelho', 'sdlk_ultimo_uso']
const NA_ABA = ['react-router-scroll-positions']

/** Uma recusa clara do back (400 com código): o pedido não foi guardado. */
function recusaDoBack(codigo: string) {
  return {
    status: 400,
    contentType: 'application/problem+json',
    body: JSON.stringify({ type: `https://sanduleak.local/erros/${codigo}`, title: 'Recusado', status: 400 }),
  }
}

async function soOQueCabeNoNavegador(page: Page): Promise<void> {
  const chaves = await page.evaluate(() => Object.keys(localStorage))
  expect(chaves.filter((chave) => !NO_NAVEGADOR.includes(chave)), 'o que ficou no armazenamento do navegador').toEqual([])
  const daAba = await page.evaluate(() => Object.keys(sessionStorage))
  expect(daAba.filter((chave) => !NA_ABA.includes(chave)), 'o que ficou no armazenamento da aba').toEqual([])
}

// Um texto de observação com 1.036 caracteres, sem espaço nas pontas, como em limite-c.
const LONGO = 'Ficou atento à roda e participou com frases curtas. '.repeat(20).slice(0, 1036)

test.beforeEach(async () => {
  test.skip(backReal, 'Usa a conta de escola e as rotas de controle do servidor falso')
  await reiniciar()
})

function noTelefone(page: Page): boolean {
  return (page.viewportSize()?.width ?? 1440) < 720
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

async function semPalavraDeSaude(page: Page, onde: string): Promise<void> {
  const texto = await textoDaTela(page)
  expect(texto.match(PROIBIDAS)?.[0] ?? null, `palavra proibida na tela da escola (${onde})`).toBeNull()
}

/** A posição do item no fio (0 é o primeiro). */
async function lugarNoFio(item: Locator): Promise<number> {
  return item.evaluate((no) => Array.from(no.parentElement?.children ?? []).indexOf(no))
}

function campoDoTexto(page: Page): Locator {
  return page.getByLabel('Observação', { exact: true })
}

test('a escola entra e cai na tela dela, não na linha do tempo', async ({ page }) => {
  // Com uma criança só, a lista leva direto à casa dela, que para a escola é a tela da escola.
  await entrarComo(page, 'escola', '/criancas')
  await expect(page).toHaveURL(new RegExp(`${ESCOLA}$`))
  await expect(page.getByRole('article', { name: 'Sobre a criança' })).toBeVisible()
  await semPalavraDeSaude(page, 'entrada da escola')
})

test('a escola lê o cartão com a crise primeiro', async ({ page, semProblemaDeAcessibilidade }) => {
  await entrarComo(page, 'escola', ESCOLA)
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Benício')
  await expect(page.getByRole('heading', { level: 1 })).toHaveCount(1)
  // O título da aba fica no histórico do navegador do computador comum: sem o nome da criança.
  await expect(page).toHaveTitle('Página da escola | Sanduleak')

  const cartao = page.getByRole('article', { name: 'Sobre a criança' })
  await expect(cartao).toBeVisible()
  await expect(cartao.locator('dt').first()).toHaveText('Numa crise')
  const crise = cartao.locator('dd').first()
  await expect(crise).toHaveText('Levar para um lugar calmo e falar baixo. Não segurar pelo braço.')
  expect(await crise.evaluate((no) => getComputedStyle(no).fontSize)).toBe(noTelefone(page) ? '20px' : '26px')
  // As outras linhas vêm depois, na ordem em que a família escreveu.
  await expect(cartao.locator('dt')).toHaveText(['Numa crise', 'Comunicação', 'O que acalma', 'Restrição alimentar'])

  // A constelação: só os três grupos, com "você" na estrela da escola. Nenhum nome de pessoa.
  const constelacao = page.getByRole('group', { name: 'Quem cuida' })
  const quemCuida = await constelacao.innerText()
  for (const grupo of ['Família', 'Saúde', 'Escola']) expect(quemCuida).toContain(grupo)
  expect(quemCuida).toMatch(/você/i)
  expect(quemCuida).not.toMatch(/Iolanda|Taíssa|Rui|Responsável|Alguém|mãe/i)

  // O aviso novo é o único ponto aceso, antes do cartão.
  const avisoNovo = page.locator(`[data-aviso="${IDS_DO_ESTADO_BASE.alertaDaFamilia}"]`)
  await expect(page.locator('[data-ponto="aceso"]')).toHaveCount(1)
  await expect(avisoNovo).toHaveAttribute('data-ponto', 'aceso')
  expect(await lugarNoFio(avisoNovo)).toBeLessThan(await lugarNoFio(page.locator('[data-item="sobre"]')))

  await semProblemaDeAcessibilidade()
  await semPalavraDeSaude(page, 'casa da escola')
})

test('com o topo encolhido no telefone, a linha da crise fica à vista', async ({ page }) => {
  test.skip(!noTelefone(page), 'Só no telefone')
  await entrarComo(page, 'escola', ESCOLA)
  const crise = page.getByRole('article', { name: 'Sobre a criança' }).locator('dd').first()
  await expect(crise).toBeVisible()
  await page.evaluate(() => window.scrollTo(0, 200))
  await expect(page.locator('[data-topo][data-rolado="true"]')).toBeVisible()
  const caixa = await crise.boundingBox()
  const doca = await page.getByRole('link', { name: 'Nova observação' }).boundingBox()
  expect(caixa && doca).toBeTruthy()
  if (!caixa || !doca) return
  // Abaixo do topo encolhido (84 px) e acima da doca.
  expect(caixa.y).toBeGreaterThanOrEqual(84)
  expect(caixa.y + caixa.height).toBeLessThanOrEqual(doca.y)
})

test('marcar ciente: o ponto apaga e o aviso não pula de lugar', async ({ page }) => {
  await entrarComo(page, 'escola', ESCOLA)
  const aviso = page.locator(`[data-aviso="${IDS_DO_ESTADO_BASE.alertaDaFamilia}"]`)
  await expect(aviso).toHaveAttribute('data-ponto', 'aceso')
  const antes = await aviso.boundingBox()
  const lugarAntes = await lugarNoFio(aviso)
  const novaObservacao = page.getByRole('link', { name: 'Nova observação' })
  await expect(novaObservacao).toHaveCount(1)

  await page.getByRole('button', { name: 'Marcar ciente do aviso da família' }).click()
  await expect(aviso.getByText(/Você marcou ciente\s*hoje às \d{1,2}h\d{2}/)).toBeVisible()
  await expect(aviso).toHaveAttribute('data-ponto', 'normal')
  await expect(page.getByRole('button', { name: /Marcar ciente/ })).toHaveCount(0)
  expect(await lugarNoFio(aviso)).toBe(lugarAntes)
  expect((await aviso.boundingBox())?.y).toBeCloseTo(antes?.y ?? -1, 0)
  // O ponto aceso passa para as observações, e "Nova observação" volta a ser o principal.
  await expect(page.locator('[data-ponto="aceso"]')).toHaveCount(1)
  await expect(page.locator('[data-item="observacoes"]')).toHaveAttribute('data-ponto', 'aceso')

  // Na próxima abertura, ele vai para depois do cartão, com os outros avisos que já têm ciente.
  await page.reload()
  if (noTelefone(page)) {
    await expect(page.getByText('2 avisos, você já marcou ciente')).toBeVisible()
    await page.getByRole('button', { name: 'Ver os 2 avisos que já têm ciente' }).click()
  }
  await expect(aviso.or(page.getByRole('article', { name: /Aviso da família/ })).first()).toBeVisible()
  const vistoDepois = page.getByRole('article', { name: /Aviso da família/ })
  await expect(vistoDepois.getByText(/Você marcou ciente/)).toBeVisible()
  if (!noTelefone(page)) {
    expect(await lugarNoFio(aviso)).toBeGreaterThan(await lugarNoFio(page.locator('[data-item="sobre"]')))
  }
  await semPalavraDeSaude(page, 'depois do ciente')
})

test('escreve e guarda uma observação, e ela aparece na lista', async ({ page, semProblemaDeAcessibilidade }) => {
  await entrarComo(page, 'escola', ESCOLA)
  await page.getByRole('link', { name: 'Nova observação' }).click()
  await expect(page).toHaveURL(new RegExp(`${OBSERVACAO}$`))
  await expect(page.getByRole('heading', { name: 'Nova observação' })).toBeVisible()
  await expect(page).toHaveTitle('Nova observação | Sanduleak')
  // No computador o tema já abre com o foco; no telefone não, para o teclado não cobrir a tela.
  if (noTelefone(page)) await expect(page.getByLabel('Tema')).not.toBeFocused()
  else await expect(page.getByLabel('Tema')).toBeFocused()
  await expect(page.getByText(/Quem lê: você e os responsáveis pela criança/)).toBeVisible()
  await expect(page.getByText(/não (pode ser editada nem apagada|dá para editar nem apagar)/)).toBeVisible()
  await semProblemaDeAcessibilidade()

  const texto = 'Brincou de pega-pega no recreio e voltou calmo para a sala.'
  await page.getByLabel('Tema').fill('Recreio')
  await campoDoTexto(page).fill(`   ${texto}   `)
  // Conta como o back: sem os espaços das pontas.
  await expect(page.getByText(`${texto.length} de 1.000`)).toBeVisible()
  await page.getByRole('button', { name: 'Guardar observação' }).click()

  await expect(page).toHaveURL(new RegExp(`${ESCOLA}$`))
  await expect(page.getByText(/Observação guardada às \d{1,2}h\d{2}\./).first()).toBeVisible()
  if (noTelefone(page)) await page.getByRole('button', { name: 'Ver a observação que você acabou de guardar' }).click()
  const nota = page.getByRole('article').filter({ hasText: texto })
  await expect(nota).toBeVisible()
  await expect(nota.getByRole('heading', { name: 'Recreio' })).toBeVisible()
  await expect(nota.getByText(/hoje, \d{1,2}h\d{2}/)).toBeVisible()
  await semPalavraDeSaude(page, 'observação guardada')

  // A lista inteira (no computador, por "Ver todas"; no telefone, aberta no lugar) tem as 6.
  if (noTelefone(page)) {
    await expect(page.getByRole('article').filter({ has: page.getByRole('heading', { level: 3 }) })).toHaveCount(6)
  } else {
    await page.getByRole('link', { name: 'Ver todas as 6 observações que você escreveu' }).click()
    await expect(page.getByRole('heading', { name: 'As observações que você escreveu' })).toBeVisible()
    await expect(page.getByRole('article')).toHaveCount(6)
    await expect(page.getByRole('article').first()).toContainText(texto)
    await semProblemaDeAcessibilidade()
    await semPalavraDeSaude(page, 'todas as observações')
    await page.getByRole('link', { name: 'Voltar à página de Benício' }).click()
    await expect(page).toHaveURL(new RegExp(`${ESCOLA}$`))
  }
})

test('passa do limite: o texto fica, o botão desliga e diz quanto cortar', async ({ page }) => {
  expect(LONGO.trim()).toHaveLength(1036)
  await entrarComo(page, 'escola', OBSERVACAO)
  await page.getByLabel('Tema').fill('Rotina')
  await campoDoTexto(page).fill(LONGO)
  await expect(page.getByText('1.036 de 1.000')).toBeVisible()
  await expect(page.getByText(/passou 36 caracteres do limite/i)).toBeVisible()
  await expect(campoDoTexto(page)).toHaveAttribute('aria-invalid', 'true')
  const guardar = page.getByRole('button', { name: /Guardar observação/ })
  await expect(guardar).toBeDisabled()
  await expect(page.getByText(noTelefone(page) ? 'Corte 36 caracteres' : 'Corte 36 caracteres para guardar.')).toBeVisible()
  await expect(campoDoTexto(page)).toHaveValue(LONGO)
  await semPalavraDeSaude(page, 'limite')

  // Cortado o excesso, o botão volta.
  await campoDoTexto(page).fill(LONGO.slice(0, 1000))
  await expect(page.getByText('1.000 de 1.000')).toBeVisible()
  await expect(guardar).toBeEnabled()
})

test('a falha ao guardar não esvazia o campo, e tentar de novo guarda', async ({ page }) => {
  await entrarComo(page, 'escola', OBSERVACAO)
  await page.route(ROTA_DA_OBSERVACAO, (rota) => rota.fulfill(recusaDoBack('dados_invalidos')))
  const texto = 'Chegou cansado. Fez duas pausas no canto calmo e participou da aula de artes.'
  await page.getByLabel('Tema').fill('Rotina')
  await campoDoTexto(page).fill(texto)
  await page.getByRole('button', { name: 'Guardar observação' }).click()

  // A recusa clara diz que não guardou.
  const naoGuardou = page.getByRole('alert').filter({ hasText: 'A observação não foi guardada.' })
  await expect(naoGuardou).toBeVisible()
  await expect(naoGuardou).toContainText('O texto continua no campo.')
  await expect(campoDoTexto(page)).toHaveValue(texto)
  await expect(page.getByLabel('Tema')).toHaveValue('Rotina')
  await expect(page).toHaveURL(new RegExp(`${OBSERVACAO}$`))
  await semPalavraDeSaude(page, 'recusa ao guardar')

  // O servidor caiu (500): não dá para saber se guardou, e a tela não diz que não guardou.
  await page.unroute(ROTA_DA_OBSERVACAO)
  await page.route(ROTA_DA_OBSERVACAO, (rota) => rota.fulfill({ status: 500, body: '' }))
  await page.getByRole('button', { name: 'Guardar observação' }).click()
  const recado = page.getByRole('alert').filter({ hasText: 'Não deu para saber se a observação foi guardada.' })
  await expect(recado).toBeVisible()
  await expect(recado).toContainText('O texto continua no campo.')
  await expect(campoDoTexto(page)).toHaveValue(texto)
  await semPalavraDeSaude(page, 'falha sem resposta ao guardar')

  // O leitor de laudos fora do ar (503) não pode virar texto na tela da escola.
  await page.unroute(ROTA_DA_OBSERVACAO)
  await page.route(ROTA_DA_OBSERVACAO, (rota) => rota.fulfill({ status: 503, body: '' }))
  await page.getByRole('button', { name: 'Guardar observação' }).click()
  await expect(recado).toContainText('O servidor não respondeu')
  await semPalavraDeSaude(page, 'falha 503 ao guardar')

  await page.unroute(ROTA_DA_OBSERVACAO)
  await page.getByRole('button', { name: 'Guardar observação' }).click()
  await expect(page).toHaveURL(new RegExp(`${ESCOLA}$`))
})

test('a resposta que se perde no caminho não vira duas observações: tentar de novo confere antes', async ({ page }) => {
  await entrarComo(page, 'escola', OBSERVACAO)
  const texto = 'Pediu para ir ao canto calmo depois do recreio e voltou sozinho para a atividade.'
  // O pedido chega ao back e a observação é guardada; a resposta volta quebrada (502), como numa queda no caminho.
  await page.route(ROTA_DA_OBSERVACAO, async (rota) => {
    await rota.fetch()
    await rota.fulfill({ status: 502, body: '' })
  })
  await page.getByLabel('Tema').fill('Canto calmo')
  await campoDoTexto(page).fill(texto)
  await page.getByRole('button', { name: 'Guardar observação' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'Não deu para saber se a observação foi guardada.' })).toBeVisible()
  await expect(campoDoTexto(page)).toHaveValue(texto)

  // De novo, agora pelo teclado (Ctrl+Enter de dentro do texto): a tela busca as observações, acha a que foi
  // guardada e volta à página, sem mandar outra.
  await page.unroute(ROTA_DA_OBSERVACAO)
  let mandadas = 0
  page.on('request', (pedido) => {
    if (pedido.method() === 'POST' && /\/observations$/.test(new URL(pedido.url()).pathname)) mandadas += 1
  })
  await campoDoTexto(page).press('Control+Enter')
  await expect(page).toHaveURL(new RegExp(`${ESCOLA}$`))
  await expect(page.getByText(/Observação guardada às \d{1,2}h\d{2}\./).first()).toBeVisible()
  expect(mandadas, 'nenhum pedido novo de guardar').toBe(0)
  const iguais = await page.evaluate(
    async ({ childId, texto }) => {
      const corpo = (await (await fetch(`/api/v1/children/${childId}/school`)).json()) as { observacoes: { texto: string }[] }
      return corpo.observacoes.filter((o) => o.texto === texto).length
    },
    { childId: CRIANCA.childId, texto },
  )
  expect(iguais, 'a observação guardada uma vez só').toBe(1)
})

test('"Voltar sem guardar" pergunta antes de descartar o que foi escrito', async ({ page }) => {
  await entrarComo(page, 'escola', OBSERVACAO)
  await campoDoTexto(page).fill('Começou a roda e')
  await page.getByRole('link', { name: noTelefone(page) ? 'Voltar' : 'Voltar sem guardar' }).click()
  const pergunta = page.getByRole('dialog', { name: 'Sair sem guardar?' })
  await expect(pergunta).toBeVisible()
  await semPalavraDeSaude(page, 'pergunta de sair sem guardar')
  await pergunta.getByRole('button', { name: 'Continuar escrevendo' }).click()
  await expect(pergunta).toBeHidden()
  await expect(campoDoTexto(page)).toHaveValue('Começou a roda e')

  // O "Sair" do alto (no computador, à vista enquanto a professora escreve) também pergunta antes.
  if (!noTelefone(page)) {
    await page.getByRole('link', { name: 'Sair', exact: true }).click()
    await expect(pergunta).toBeVisible()
    await pergunta.getByRole('button', { name: 'Continuar escrevendo' }).click()
    await expect(campoDoTexto(page)).toHaveValue('Começou a roda e')
  }

  await page.getByRole('link', { name: noTelefone(page) ? 'Voltar' : 'Voltar sem guardar' }).click()
  await page.getByRole('dialog', { name: 'Sair sem guardar?' }).getByRole('button', { name: 'Sair sem guardar' }).click()
  await expect(page).toHaveURL(new RegExp(`${ESCOLA}$`))
})

test('a escola que digita o endereço da linha do tempo ou de Exames lê "não encontramos", sem nada da criança', async ({ page }) => {
  const leituras: string[] = []
  page.on('request', (pedido) => {
    const caminho = new URL(pedido.url()).pathname
    if (LEITURA_DE_SAUDE.test(caminho)) leituras.push(caminho)
  })
  const caminhos = [
    CASA,
    `${CASA}/exames`,
    `${CASA}/exames/hemoglobina_glicada`,
    `${CASA}/registro/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}`,
    `${CASA}/laudo/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}`,
    `${CASA}/enviar`,
  ]
  await entrarComo(page, 'escola', caminhos[0])
  for (const caminho of caminhos) {
    if (caminho !== caminhos[0]) await page.goto(caminho)
    await expect(page.getByRole('heading', { level: 1, name: 'Não encontramos esta página' })).toBeVisible()
    // Nem o nome da criança, nem a navegação, nem o topo da casa: a mesma tela de um endereço que não existe.
    await expect(page.getByText('Benício')).toHaveCount(0)
    await expect(page.getByRole('navigation', { name: 'Seções' })).toHaveCount(0)
    await expect(page).toHaveTitle('Não encontramos esta página | Sanduleak')
    await semPalavraDeSaude(page, caminho)
  }

  // Exames e um laudo dizem exatamente o mesmo que um endereço que não existe: nada conta que a tela existe.
  const telaDe = async (caminho: string) => {
    await page.goto(caminho)
    await expect(page.getByRole('heading', { level: 1, name: 'Não encontramos esta página' })).toBeVisible()
    if (!noTelefone(page)) await expect(page.getByText(PESSOAS.escola.nome)).toBeVisible()
    await expect(page.getByRole('link', { name: 'Sair' })).toBeVisible()
    return page.evaluate(() => `${document.title}\n${document.body.innerText}`)
  }
  const queNaoExiste = await telaDe(`${CASA}/endereco-que-nao-existe`)
  expect(await telaDe(`${CASA}/exames`)).toBe(queNaoExiste)
  expect(await telaDe(`${CASA}/laudo/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}`)).toBe(queNaoExiste)
  expect(leituras, 'leituras de saúde pedidas pela escola').toEqual([])
  // "Ir para as crianças" leva de volta à tela dela.
  await page.getByRole('link', { name: 'Ir para as crianças' }).click()
  await expect(page).toHaveURL(new RegExp(`${ESCOLA}$`))
  await expect(page.getByRole('article', { name: 'Sobre a criança' })).toBeVisible()
})

test('"não encontramos": endereço que não existe e acesso encerrado dizem o mesmo', async ({ page }) => {
  await entrarComo(page, 'escola', `/c/${QUE_NAO_EXISTE}/escola`)
  await expect(page.getByRole('heading', { name: 'Não encontramos esta página' })).toBeVisible()
  await expect(page.getByText('Benício')).toHaveCount(0)
  await semPalavraDeSaude(page, 'endereço que não existe')

  await page.route(ROTA_DA_ESCOLA, (rota) =>
    rota.fulfill({
      status: 404,
      contentType: 'application/problem+json',
      body: JSON.stringify({ type: 'https://sanduleak.local/erros/nao_encontrado', title: 'Não encontrado', status: 404 }),
    }),
  )
  await page.goto(ESCOLA)
  await expect(page.getByRole('heading', { name: 'Não encontramos esta página' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Ver a lista de crianças' })).toBeVisible()
  await expect(page).toHaveTitle('Página da escola | Sanduleak')
  await semPalavraDeSaude(page, 'acesso encerrado')
})

test('a família ainda não escreveu o cartão e não há avisos: sem buraco e sem culpar ninguém', async ({ page, semProblemaDeAcessibilidade }) => {
  await page.route(ROTA_DA_ESCOLA, (rota) =>
    rota.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ sobre: null, alertas: [], observacoes: [] }) }),
  )
  await entrarComo(page, 'escola', ESCOLA)
  const cartao = page.getByRole('article', { name: 'Sobre a criança' })
  await expect(cartao).toContainText('Aqui aparece o que a família escrever sobre Benício')
  await expect(cartao).toContainText('Até lá, vale combinar esses pontos direto com a família.')
  await expect(page.locator('[data-item="sobre"]')).toHaveAttribute('data-ponto', 'futuro')
  await expect(page.getByText(/^Nenhum aviso para a escola\./)).toBeVisible()
  await expect(page.getByText(/^Nenhuma (observação )?ainda\./)).toBeVisible()
  await expect(page.locator('[data-ponto="aceso"]')).toHaveCount(1)
  await expect(page.locator('[data-item="observacoes"]')).toHaveAttribute('data-ponto', 'aceso')
  await semProblemaDeAcessibilidade()
  await semPalavraDeSaude(page, 'vazio')
})

test('carregando e falha ao buscar: o fio espera, e "Tentar de novo" traz a página', async ({ page }) => {
  let soltar: () => void = () => undefined
  const segurar = new Promise<void>((pronto) => {
    soltar = pronto
  })
  await page.route(ROTA_DA_ESCOLA, async (rota) => {
    await segurar
    await rota.fulfill({ status: 500, body: '' })
  })
  await entrarComo(page, 'escola', ESCOLA)
  await expect(page.getByText('Buscando a página de Benício')).toBeVisible()
  await semPalavraDeSaude(page, 'carregando')
  expect(await page.getByRole('group', { name: 'Quem cuida' }).innerText()).not.toMatch(/Responsável|Alguém|Iolanda|Taíssa/)
  soltar()

  await expect(page.getByRole('heading', { name: 'Não deu para abrir a página de Benício' })).toBeVisible()
  await expect(page.getByText('O servidor não respondeu. Tente de novo daqui a pouco.')).toBeVisible()
  // Nem na falha o título da aba leva o nome da criança.
  await expect(page).toHaveTitle('Página da escola | Sanduleak')
  await semPalavraDeSaude(page, 'falha ao buscar')
  await page.unroute(ROTA_DA_ESCOLA)
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(page.getByRole('article', { name: 'Sobre a criança' })).toBeVisible()
})

test('sem uso, a tela avisa; "Continuar aqui" volta; sem ninguém, a entrada fecha e o texto se perde', async ({ page }) => {
  await page.clock.install()
  await entrarComo(page, 'escola', OBSERVACAO)
  const texto = 'Ficou no banco no começo do recreio e depois'
  await page.getByLabel('Tema').fill('Recreio')
  await campoDoTexto(page).fill(texto)

  const aviso = page.getByRole('dialog', { name: 'A entrada vai fechar' })
  await page.clock.fastForward('08:30')
  await expect(aviso).toBeHidden()
  await page.clock.fastForward('01:00')
  await expect(aviso).toBeVisible()
  await expect(aviso).toContainText('a entrada fecha sozinha em 1 minuto')
  await expect(aviso).toContainText('Se a entrada fechar, o texto se perde.')
  await semPalavraDeSaude(page, 'aviso de saída')
  // Esc não basta: o aviso pede que alguém diga, com o botão, que ainda está ali.
  await page.keyboard.press('Escape')
  await expect(aviso).toBeVisible()

  await aviso.getByRole('button', { name: 'Continuar aqui' }).click()
  await expect(aviso).toBeHidden()
  await expect(campoDoTexto(page)).toHaveValue(texto)

  // De novo, e desta vez ninguém toca: a entrada fecha de verdade.
  await page.clock.fastForward('09:30')
  await expect(aviso).toBeVisible()
  await page.clock.fastForward('01:00')
  await expect(page).toHaveURL(/\/entrar/)
  const status = await page.evaluate(async () => (await fetch('/api/v1/me/children')).status)
  expect(status).toBe(401)
  // Nada da conta ficou: nem o instante do último uso, nem o título com a página da escola.
  expect(await page.evaluate(() => localStorage.getItem('sdlk_ultimo_uso'))).toBeNull()
  await soOQueCabeNoNavegador(page)
  await expect(page).toHaveTitle('Entrar | Sanduleak')

  // Quem entrar de novo encontra o campo vazio.
  await entrarComo(page, 'escola', OBSERVACAO)
  await expect(campoDoTexto(page)).toHaveValue('')
})

test('a saída que não chegou ao servidor: a tela de entrar avisa e tenta de novo quando a conexão volta', async ({ page }) => {
  await page.clock.install()
  await entrarComo(page, 'escola', ESCOLA)
  await expect(page.getByRole('article', { name: 'Sobre a criança' })).toBeVisible()
  // O servidor não responde ao pedido de sair (as duas tentativas).
  await page.route('**/api/v1/auth/logout', (rota) => rota.fulfill({ status: 503, body: '' }))
  await page.clock.fastForward('09:30')
  await page.clock.fastForward('01:00')
  await expect(page).toHaveURL(/\/entrar/)
  const aviso = page.getByRole('alert').filter({ hasText: /A entrada talvez ainda esteja aberta neste (computador|celular)\./ })
  await expect(aviso).toBeVisible()
  await expect(aviso).toContainText('A saída não chegou ao servidor. Quando a conexão voltar, a tela tenta de novo sozinha.')
  // O perigo de verdade: o cookie ainda vale.
  expect(await page.evaluate(async () => (await fetch('/api/v1/me/children')).status)).toBe(200)
  await semPalavraDeSaude(page, 'saída pendente')

  // "Tentar sair de novo" com o servidor ainda fora: o aviso fica.
  await aviso.getByRole('button', { name: 'Tentar sair de novo' }).click()
  await expect(aviso.getByRole('button', { name: 'Tentar sair de novo' })).toBeVisible()
  await expect(aviso).toBeVisible()

  // A conexão volta: a tela tenta sozinha, o back fecha a sessão e o aviso some.
  await page.unroute('**/api/v1/auth/logout')
  await page.context().setOffline(true)
  await page.context().setOffline(false)
  await expect(aviso).toHaveCount(0)
  expect(await page.evaluate(async () => (await fetch('/api/v1/me/children')).status)).toBe(401)
})

test('a saída por falta de uso vale também fora da página da criança', async ({ page }) => {
  await page.clock.install()
  await entrarComo(page, 'escola', '/sair')
  await expect(page.getByRole('heading', { level: 1, name: /^Sair neste/ })).toBeVisible()
  const aviso = page.getByRole('dialog', { name: 'A entrada vai fechar' })
  await page.clock.fastForward('09:30')
  await expect(aviso).toBeVisible()
  await expect(aviso).toContainText('as crianças da sua conta')
  await expect(aviso).not.toContainText('Benício')
  await page.clock.fastForward('01:00')
  await expect(page).toHaveURL(/\/entrar/)
  expect(await page.evaluate(async () => (await fetch('/api/v1/me/children')).status)).toBe(401)
})

test('duas abas: o uso numa conta para a outra, e quando a entrada fecha, fecha nas duas', async ({ page }) => {
  test.skip(noTelefone(page), 'Duas abas do computador da escola')
  await page.clock.install()
  await entrarComo(page, 'escola', ESCOLA)
  await expect(page.getByRole('article', { name: 'Sobre a criança' })).toBeVisible()
  const outra = await page.context().newPage()
  await outra.goto(OBSERVACAO)
  await expect(outra.getByRole('heading', { name: 'Nova observação' })).toBeVisible()
  const texto = 'Participou da roda e contou do passeio'
  await outra.getByLabel('Tema').fill('Roda')
  await campoDoTexto(outra).fill(texto)

  const avisoNaCasa = page.getByRole('dialog', { name: 'A entrada vai fechar' })
  const avisoNaOutra = outra.getByRole('dialog', { name: 'A entrada vai fechar' })
  // Doze minutos com a professora escrevendo só na segunda aba: a primeira, parada, não avisa nem derruba a sessão.
  for (let vez = 0; vez < 4; vez += 1) {
    await page.clock.fastForward('03:00')
    await campoDoTexto(outra).press('End')
  }
  await expect(avisoNaCasa).toBeHidden()
  await expect(avisoNaOutra).toBeHidden()
  await expect(page).toHaveURL(new RegExp(`${ESCOLA}$`))
  await expect(campoDoTexto(outra)).toHaveValue(texto)
  expect(await page.evaluate(async () => (await fetch('/api/v1/me/children')).status)).toBe(200)
  // No navegador, só o instante do último uso e o identificador do aparelho: nada da criança, nada do texto.
  await soOQueCabeNoNavegador(page)
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain('Roda')

  // Ninguém nas duas: as duas avisam; a do texto diz que ele se perde.
  await page.clock.fastForward('09:10')
  await expect(avisoNaCasa).toBeVisible()
  await expect(avisoNaOutra).toBeVisible()
  await expect(avisoNaOutra).toContainText('Se a entrada fechar, o texto se perde.')
  await expect(avisoNaCasa).not.toContainText('o texto se perde')
  // "Continuar aqui" numa aba vale para as duas.
  await avisoNaCasa.getByRole('button', { name: 'Continuar aqui' }).click()
  await expect(avisoNaCasa).toBeHidden()
  await expect(avisoNaOutra).toBeHidden()
  await expect(campoDoTexto(outra)).toHaveValue(texto)

  // E ninguém mais: a entrada fecha, e fecha nas duas.
  await page.clock.fastForward('10:30')
  await expect(page).toHaveURL(/\/entrar/)
  await expect(outra).toHaveURL(/\/entrar/)
  // O campo com o texto saiu junto com a página.
  await expect(campoDoTexto(outra)).toHaveCount(0)
  expect(await page.evaluate(async () => (await fetch('/api/v1/me/children')).status)).toBe(401)
  await outra.close()
})

test('nenhum estado da escola mostra exame, laudo, valor, curva nem gráfico', async ({ page }) => {
  await entrarComo(page, 'escola', ESCOLA)
  await expect(page.getByRole('article', { name: 'Sobre a criança' })).toBeVisible()
  await semPalavraDeSaude(page, 'casa com aviso novo')

  if (noTelefone(page)) {
    await page.getByRole('button', { name: 'Conta' }).click()
    await expect(page.getByRole('dialog', { name: 'Conta' })).toBeVisible()
    await semPalavraDeSaude(page, 'folha da conta')
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: 'Ver o aviso que já tem ciente' }).click()
    await page.getByRole('button', { name: 'Ver as 5 observações que você escreveu' }).click()
    await semPalavraDeSaude(page, 'avisos e observações abertos no lugar')
  }

  await page.getByRole('button', { name: 'Marcar ciente do aviso da família' }).click()
  await expect(page.getByText(/Você marcou ciente/).first()).toBeVisible()
  await semPalavraDeSaude(page, 'ciente')

  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
  await semPalavraDeSaude(page, 'topo encolhido')

  await page.goto(OBSERVACAO)
  await expect(page.getByRole('heading', { name: 'Nova observação' })).toBeVisible()
  await semPalavraDeSaude(page, 'nova observação')
  await page.getByRole('button', { name: 'Guardar observação' }).click()
  await expect(page.getByText('Escreva o tema: uma palavra ou frase curta.')).toBeVisible()
  await semPalavraDeSaude(page, 'tema em branco')
  await page.getByLabel('Tema').fill('t'.repeat(105))
  await expect(page.getByText(/O tema passou 5 caracteres do limite/)).toBeVisible()
  await semPalavraDeSaude(page, 'tema longo')

  await page.goto(`${OBSERVACAO}?ver=todas`)
  await expect(page.getByRole('heading', { name: 'As observações que você escreveu' })).toBeVisible()
  await semPalavraDeSaude(page, 'todas as observações')
})
