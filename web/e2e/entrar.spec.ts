// Entrar e escolher a criança, de ponta a ponta, contra o servidor falso (maquetes/60-entrar.html).
// Caminho principal: pedir o link na tela, ler o link na caixa de saída, abrir num navegador novo, digitar o código
// do SMS, cair na lista como a médica e abrir uma criança. E também: criar o histórico como conta nova, sair, os
// erros (dados do pedido, muitos pedidos, código errado, link vencido) e os estados que o servidor falso não tem
// (vínculo aprovado e recusado, muitas crianças), montados trocando a resposta da lista.
//
// Com CAPTURAS_60=<pasta>, o último bloco tira uma captura de cada estado (computador e telefone), parada, para
// olhar ao lado dos quadros da maquete.
import type { Page, Route } from '@playwright/test'
import { codigoDoAviso, esperarAviso, reiniciar } from './apoio/duplo.ts'
import { CRIANCA, PESSOAS, codigoDoSms, entrarComo, pedirLinkDeEntrada, type ChaveDaPessoa } from './apoio/entrar.ts'
import { expect, test } from './apoio/teste.ts'

const backReal = process.env.E2E_BACK_REAL === '1'
const PASTA_DAS_CAPTURAS = process.env.CAPTURAS_60

test.beforeEach(() => {
  test.skip(backReal, 'Usa as contas, a caixa de saída e as rotas de controle do servidor falso')
})

function noTelefone(): boolean {
  return test.info().project.name === 'telefone'
}

/** O link do e-mail como a pessoa abre, opcionalmente parado (capturas). */
function comoAberto(link: string, parado = false): string {
  return parado ? link.replace('/entrar#', '/entrar?parado=1#') : link
}

async function pedirNaTela(page: Page, email: string, celular: string): Promise<void> {
  await page.getByLabel('E-mail').fill(email)
  await page.getByLabel('Celular, com DDD').fill(celular)
  await page.getByRole('button', { name: 'Pedir o link' }).click()
}

/** O 429 vem do framework, sem código e sem prazo (Api/Program.cs:80-87). */
async function responderMuitosPedidos(route: Route): Promise<void> {
  await route.fulfill({
    status: 429,
    contentType: 'application/problem+json',
    body: JSON.stringify({ type: 'https://tools.ietf.org/html/rfc6585#section-4', title: 'Too Many Requests', status: 429 }),
  })
}

const LISTA_DE_CRIANCAS = /\/api\/v1\/me\/children(\?|$)/

interface CriancaDaResposta {
  childId: string
  nome: string
  perfil: string | null
  nivel: string | null
  vinculo: string | null
  dataNascimento?: string | null
  laudosAConferir?: number
}

/** Troca a lista que o servidor falso manda (o duplo não tem fila do time nem 14 crianças). */
async function trocarALista(page: Page, mudar: (itens: CriancaDaResposta[]) => CriancaDaResposta[]): Promise<void> {
  await page.route(LISTA_DE_CRIANCAS, async (route) => {
    const resposta = await route.fetch()
    const corpo = (await resposta.json()) as { items: CriancaDaResposta[]; nextCursor: string | null }
    await route.fulfill({ response: resposta, json: { ...corpo, items: mudar(corpo.items) } })
  })
}

const HISTORICO_PEDIDO = '01926a00-0000-7000-8000-0000000000e1'

/**
 * O que o front pode deixar no navegador: o identificador do aparelho e o instante do último uso; no armazenamento da
 * aba, só as posições de rolagem do roteador (por chave de navegação, sem dado de ninguém).
 */
const NO_NAVEGADOR = ['sdlk_aparelho', 'sdlk_ultimo_uso']
const NA_ABA = ['react-router-scroll-positions']

async function soOQueCabeNoNavegador(page: Page): Promise<void> {
  const chaves = await page.evaluate(() => Object.keys(localStorage))
  expect(chaves.filter((chave) => !NO_NAVEGADOR.includes(chave)), 'o que ficou no armazenamento do navegador').toEqual([])
  const daAba = await page.evaluate(() => Object.keys(sessionStorage))
  expect(daAba.filter((chave) => !NA_ABA.includes(chave)), 'o que ficou no armazenamento da aba').toEqual([])
}

/** Nenhum endereço da aba guarda o token do link de entrada. */
async function semTokenNoEndereco(page: Page): Promise<void> {
  expect(page.url()).not.toMatch(/[#&?]t=/)
  expect(await page.evaluate(() => window.location.hash)).toBe('')
}

/**
 * Abre o link do e-mail na página e clica em Entrar. Num navegador que a conta ainda não conhece, digita o código do
 * SMS. Termina na casa da criança (a família tem uma só) ou na lista.
 */
async function abrirOLinkEEntrar(pagina: Page, chave: ChaveDaPessoa, link: string): Promise<void> {
  await pagina.goto(link)
  await expect(pagina).toHaveURL(/\/entrar\/link$/)
  const desde = new Date(Date.now() - 1000)
  await pagina.getByRole('button', { name: 'Entrar', exact: true }).click()
  const pedeCodigo = pagina.getByRole('heading', { level: 2, name: 'Digite o código do SMS' })
  await expect(pedeCodigo.or(pagina.locator('main#conteudo')).or(pagina.getByRole('heading', { level: 1, name: 'Escolha a criança' }))).toBeVisible()
  if (await pedeCodigo.isVisible()) {
    await pagina.getByRole('textbox', { name: 'Código' }).fill(await codigoDoSms(chave, desde))
    await pagina.getByRole('button', { name: 'Entrar', exact: true }).click()
  }
}

/** Desde o primeiro desenho de cada página, marca se apareceu na tela alguma criança que só a médica acompanha. */
async function vigiarCriancasDaMedica(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const daMedica = /Leocádia|Cassiana|Eurico|Jacira|Odélia|Teodoro|Vitório/
    const janela = window as unknown as { viuCriancaDaMedica?: boolean }
    const olhar = () => {
      if (daMedica.test(document.body?.innerText ?? '') || daMedica.test(document.title)) janela.viuCriancaDaMedica = true
    }
    new MutationObserver(olhar).observe(document, { subtree: true, childList: true, characterData: true })
  })
}

/**
 * Zera a marca. Abrir o link de entrada a partir de /entrar muda só o fragmento do endereço: é a mesma página, e a
 * marca da lista da própria médica, de antes de sair, continuaria ligada.
 */
async function zerarVigia(page: Page): Promise<void> {
  await page.evaluate(() => {
    ;(window as unknown as { viuCriancaDaMedica?: boolean }).viuCriancaDaMedica = false
  })
}

async function viuCriancaDaMedica(page: Page): Promise<boolean> {
  return page.evaluate(() => (window as unknown as { viuCriancaDaMedica?: boolean }).viuCriancaDaMedica === true)
}

function vinculoDaFamilia(vinculo: 'pendente' | 'aprovado' | 'recusado'): CriancaDaResposta {
  return {
    childId: HISTORICO_PEDIDO,
    nome: 'Benício Pedrassi Ervedal',
    perfil: vinculo === 'aprovado' ? 'responsavel' : null,
    nivel: null,
    vinculo,
    dataNascimento: '2017-08-31',
    laudosAConferir: 0,
  }
}

/** As seis crianças a mais de criancas-muitas-c, para a médica acompanhar 14. */
const MAIS_SEIS: CriancaDaResposta[] = [
  ['d1', 'Gaspar Ilvedo Montasso', 'tudo', 1],
  ['d2', 'Augusta Prevelin Sorrade', 'essencial', 0],
  ['d3', 'Cândido Belmar Ostrelo', 'tudo', 0],
  ['d4', 'Hortênsia Valquer Aminto', 'tudo', 0],
  ['d5', 'Matilde Crovane Esperim', 'essencial', 0],
  ['d6', 'Raul Tessanor Bivaldi', 'tudo', 0],
].map(([fim, nome, nivel, laudos]) => ({
  childId: `01926a00-0000-7000-8000-0000000000${fim}`,
  nome: String(nome),
  perfil: `profissional_${nivel}`,
  nivel: String(nivel),
  vinculo: null,
  dataNascimento: '2017-01-01',
  laudosAConferir: Number(laudos),
}))

/** Arquivos de prova fictícios, com a assinatura que o back confere (PDF e JPEG) e o tamanho pedido. */
function arquivo(nome: string, tipo: 'pdf' | 'jpg', bytes: number) {
  const cabeca = tipo === 'pdf' ? Buffer.from('%PDF-1.4\n% Documento fictício, gerado para teste de software\n') : Buffer.from([0xff, 0xd8, 0xff, 0xe0])
  const buffer = Buffer.alloc(Math.max(bytes, cabeca.length), 0x20)
  cabeca.copy(buffer)
  return { name: nome, mimeType: tipo === 'pdf' ? 'application/pdf' : 'image/jpeg', buffer }
}

test.describe('entrar', () => {
  test('a médica pede o link, abre num navegador novo, digita o código e abre uma criança', async ({ page, semProblemaDeAcessibilidade }) => {
    await reiniciar()
    const { email, celular } = PESSOAS.medica
    await page.goto('/entrar')
    await expect(page.getByRole('heading', { level: 1, name: 'Entrar no Sanduleak' })).toBeVisible()
    await semProblemaDeAcessibilidade()

    const desde = new Date(Date.now() - 1000)
    await pedirNaTela(page, email, celular)
    await expect(page.getByRole('heading', { level: 2, name: 'Abra o link no seu e-mail' })).toBeFocused()
    await expect(page.getByText(`Para ${email}`)).toBeVisible()
    await semProblemaDeAcessibilidade()

    const aviso = await esperarAviso(email, desde)
    const link = /(https?:\/\/\S+#t=[A-Za-z0-9_-]+)/.exec(aviso.texto)?.[1]
    expect(link, 'o e-mail traz o link de entrada').toBeTruthy()
    await page.goto(link ?? '')
    // O token sai do endereço assim que a tela o lê: nem a barra de endereço nem o histórico da aba ficam com ele.
    await expect(page).toHaveURL(/\/entrar\/link$/)
    await semTokenNoEndereco(page)
    await expect(page.getByRole('heading', { level: 2, name: noTelefone() ? 'Entrar neste celular' : 'Entrar neste computador' })).toBeVisible()
    await expect(page).toHaveTitle('Abrir o link de entrada | Sanduleak')
    await semProblemaDeAcessibilidade()

    // Este navegador é novo para a conta: o clique manda o código por SMS.
    const desdeOSms = new Date(Date.now() - 1000)
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await expect(page.getByRole('heading', { level: 2, name: 'Digite o código do SMS' })).toBeFocused()
    await semProblemaDeAcessibilidade()
    await page.getByRole('textbox', { name: 'Código' }).fill(await codigoDoSms('medica', desdeOSms))
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()

    await expect(page).toHaveURL(/\/criancas$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Escolha a criança' })).toBeVisible()
    await expect(page).toHaveTitle('Escolha a criança | Sanduleak')
    await semTokenNoEndereco(page)
    await soOQueCabeNoNavegador(page)
    const linhas = page.getByRole('list', { name: 'Crianças' }).getByRole('link')
    await expect(linhas).toHaveCount(8)
    await expect(linhas.first()).toContainText('Leocádia Morvante Isquel')
    await expect(linhas.first()).toContainText('2 laudos esperam você conferir')
    await expect(linhas.nth(1)).toContainText('1 laudo espera você conferir')
    await semProblemaDeAcessibilidade()

    await page.getByRole('link', { name: /Benício Pedrassi Ervedal/ }).click()
    await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
    // A médica, nível tudo, lê o nome da criança no título da aba: com duas crianças em duas abas, sabe qual é qual.
    await expect(page).toHaveTitle('Benício: Linha do tempo | Sanduleak')
  })

  test('os dados do pedido são conferidos antes de mandar', async ({ page, semProblemaDeAcessibilidade }) => {
    await page.goto('/entrar')
    await page.getByRole('button', { name: 'Pedir o link' }).click()
    await expect(page.getByText('Escreva o seu e-mail.')).toBeVisible()
    await expect(page.getByText('Escreva o seu celular, com DDD.')).toBeVisible()
    await expect(page.getByLabel('E-mail')).toBeFocused()
    await expect(page.getByLabel('E-mail')).toHaveAttribute('aria-invalid', 'true')

    await pedirNaTela(page, 'iolanda@quintal', '(00) 9000')
    await expect(page.getByText(/Confira o e-mail/)).toBeVisible()
    await expect(page.getByText(/Falta número/)).toBeVisible()
    await semProblemaDeAcessibilidade()
  })

  test('muitos pedidos da mesma rede (429) avisam na folha, sem código', async ({ page, semProblemaDeAcessibilidade }) => {
    await page.route('**/api/v1/auth/link', responderMuitosPedidos)
    await page.goto('/entrar')
    await pedirNaTela(page, PESSOAS.medica.email, PESSOAS.medica.celular)
    const alerta = page.getByRole('alert')
    await expect(alerta).toContainText('Muitos pedidos desta rede em pouco tempo.')
    await expect(alerta).toContainText('Espere 1 minuto e peça de novo.')
    await expect(page.getByRole('heading', { level: 1, name: 'Entrar no Sanduleak' })).toBeVisible()
    await semProblemaDeAcessibilidade()
  })

  test('link pedido: pedir outro e trocar o e-mail', async ({ page }) => {
    await reiniciar()
    await page.goto('/entrar')
    await pedirNaTela(page, PESSOAS.familia.email, PESSOAS.familia.celular)
    await expect(page.getByRole('heading', { name: 'Abra o link no seu e-mail' })).toBeVisible()
    await page.getByRole('button', { name: 'Pedir outro link' }).click()
    await expect(page.getByRole('status').filter({ hasText: 'Pedimos outro link.' })).toBeVisible()
    await page.getByRole('button', { name: 'Trocar o e-mail' }).click()
    await expect(page.getByLabel('E-mail')).toBeFocused()
    await expect(page.getByLabel('E-mail')).toHaveValue(PESSOAS.familia.email)
  })

  test('código errado avisa colado ao campo, e o certo entra', async ({ page, semProblemaDeAcessibilidade }) => {
    await reiniciar()
    const { link } = await pedirLinkDeEntrada('medica')
    await page.goto(link)
    const desde = new Date(Date.now() - 1000)
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    const certo = codigoDoAviso((await esperarAviso(PESSOAS.medica.celular, desde)).texto)
    const errado = certo.slice(0, 5) + String((Number(certo[5]) + 1) % 10)

    const campo = page.getByRole('textbox', { name: 'Código' })
    await campo.fill('4829')
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('Faltam números.')

    await campo.fill(errado)
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('Este código não confere ou já venceu.')
    await expect(campo).toHaveAttribute('aria-invalid', 'true')
    await expect(campo).toBeFocused()
    await semProblemaDeAcessibilidade()

    await campo.fill(certo)
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await expect(page).toHaveURL(/\/criancas$/)
  })

  test('link vencido, usado ou incompleto manda pedir outro', async ({ page, semProblemaDeAcessibilidade }) => {
    await reiniciar()
    await page.goto('/entrar#t=TokenQueNaoExisteMais123')
    await expect(page).toHaveURL(/\/entrar\/link$/)
    await semTokenNoEndereco(page)
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await expect(page.getByRole('heading', { level: 2, name: 'Este link não vale mais' })).toBeFocused()
    await semProblemaDeAcessibilidade()
    await page.getByRole('link', { name: 'Pedir outro link' }).click()
    await expect(page).toHaveURL(/\/entrar$/)

    await page.goto('/entrar/link')
    await expect(page.getByRole('heading', { level: 2, name: 'Este link não vale mais' })).toBeVisible()
  })

  test('troca de conta na mesma aba: nada da conta que saiu aparece para a que entrou', async ({ page }) => {
    await reiniciar()
    await vigiarCriancasDaMedica(page)
    await entrarComo(page, 'medica', '/criancas')
    await expect(page.getByText('Leocádia Morvante Isquel')).toBeVisible()

    // A médica sai pela tela de sair: a memória da aba é apagada, e nada dela fica no navegador.
    await page.getByRole('link', { name: 'Sair' }).click()
    await page.getByRole('button', { name: 'Sair', exact: true }).click()
    await expect(page).toHaveURL(/\/entrar$/)
    await expect(page).toHaveTitle('Entrar | Sanduleak')
    await expect(page.getByText('Leocádia Morvante Isquel')).toHaveCount(0)
    await soOQueCabeNoNavegador(page)
    // Daqui em diante, nada da médica pode aparecer: nem na tela de entrar, nem para a família.
    await zerarVigia(page)

    // A família entra na mesma aba, pelo link do e-mail.
    const { link } = await pedirLinkDeEntrada('familia')
    await abrirOLinkEEntrar(page, 'familia', link)
    await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Benício Pedrassi Ervedal/)
    await expect(page).toHaveTitle('Benício: Linha do tempo | Sanduleak')
    expect(await viuCriancaDaMedica(page), 'alguma criança da médica apareceu para a família').toBe(false)

    // Sem passar por "Sair": a médica entra de novo por cima, e a lista é a dela, sem nada da família de antes.
    const { link: daMedica } = await pedirLinkDeEntrada('medica')
    await abrirOLinkEEntrar(page, 'medica', daMedica)
    await expect(page.getByRole('heading', { level: 1, name: 'Escolha a criança' })).toBeVisible()
    await expect(page.getByRole('list', { name: 'Crianças' }).getByRole('link')).toHaveCount(8)
    await soOQueCabeNoNavegador(page)
  })

  test('outra conta que entra em outra aba: esta aba larga a conta de antes e recomeça pela lista de quem entrou', async ({ page }) => {
    await reiniciar()
    await entrarComo(page, 'medica', '/criancas')
    await expect(page.getByText('Leocádia Morvante Isquel')).toBeVisible()
    const outra = await page.context().newPage()
    const { link } = await pedirLinkDeEntrada('familia')
    await abrirOLinkEEntrar(outra, 'familia', link)
    await expect(outra).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
    // A primeira aba, que mostrava a lista da médica, agora manda o cookie da família: recomeça pela lista dela, que
    // tem uma criança só e leva direto à casa do Benício.
    await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
    await expect(page.getByText('Leocádia Morvante Isquel')).toHaveCount(0)
    await outra.close()
  })

  test('a mesma conta que entra de novo em outra aba não mexe nesta: o texto digitado continua', async ({ page }) => {
    await reiniciar()
    const observacao = `/c/${CRIANCA.childId}/escola/observacao`
    await entrarComo(page, 'escola', observacao)
    const texto = 'Chegou animado e contou do fim de semana na roda'
    await page.getByLabel('Tema').fill('Roda')
    await page.getByLabel('Observação', { exact: true }).fill(texto)
    // Uma marca na página: some se a aba recarregar.
    await page.evaluate(() => {
      ;(window as unknown as { mesmaPagina?: boolean }).mesmaPagina = true
    })

    // A professora abre um link de entrada da mesma conta em outra aba. Esta aba relê a conta do cookie e compara.
    const releu = page.waitForResponse((resposta) => new URL(resposta.url()).pathname === '/api/v1/me')
    const outra = await page.context().newPage()
    const { link } = await pedirLinkDeEntrada('escola')
    await abrirOLinkEEntrar(outra, 'escola', link)
    await expect(outra).toHaveURL(new RegExp(`/c/${CRIANCA.childId}/escola$`))
    await releu
    await page.evaluate(() => new Promise((pronto) => requestAnimationFrame(() => setTimeout(pronto, 0))))
    // A mesma conta: nem recarga, nem limpeza; o que estava digitado continua.
    await expect(page).toHaveURL(new RegExp(`${observacao}$`))
    expect(await page.evaluate(() => (window as unknown as { mesmaPagina?: boolean }).mesmaPagina)).toBe(true)
    await expect(page.getByLabel('Observação', { exact: true })).toHaveValue(texto)
    await expect(page.getByLabel('Tema')).toHaveValue('Roda')

    // Outra conta (a família) entra na outra aba: esta aba larga a escola e recomeça pela família.
    const { link: daFamilia } = await pedirLinkDeEntrada('familia')
    await abrirOLinkEEntrar(outra, 'familia', daFamilia)
    await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
    await expect(page.getByLabel('Observação', { exact: true })).toHaveCount(0)
    await outra.close()
  })

  test('sair numa aba fecha a entrada nas outras', async ({ page }) => {
    await reiniciar()
    await entrarComo(page, 'medica', `/c/${CRIANCA.childId}`)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Benício Pedrassi Ervedal/)
    const outra = await page.context().newPage()
    await outra.goto('/sair')
    await outra.getByRole('button', { name: 'Sair', exact: true }).click()
    await expect(outra).toHaveURL(/\/entrar$/)
    await expect(page).toHaveURL(/\/entrar$/)
    await expect(page.getByText('Benício Pedrassi Ervedal')).toHaveCount(0)
    await outra.close()
  })

  test('o link já usado não entra de novo', async ({ page }) => {
    await reiniciar()
    const { link } = await pedirLinkDeEntrada('medica')
    await page.goto(link)
    const desde = new Date(Date.now() - 1000)
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await page.getByRole('textbox', { name: 'Código' }).fill(await codigoDoSms('medica', desde))
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await expect(page).toHaveURL(/\/criancas$/)
    await page.goto(link)
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Este link não vale mais' })).toBeVisible()
  })
})

/** Onde acaba a folha do passo da vez (a seção com o ponto aceso), contado do alto da janela, sem rolar. */
async function fimDaFolha(page: Page, titulo: string): Promise<number> {
  const folha = page.locator('section').filter({ has: page.getByRole('heading', { name: titulo }) }).first()
  const caixa = await folha.boundingBox()
  if (!caixa) throw new Error(`A folha "${titulo}" não apareceu`)
  return caixa.y + caixa.height
}

test.describe('a folha de entrar cabe na janela, sem rolar', () => {
  test('num notebook baixo (1280 x 620): pedir o link, link pedido e o código', async ({ page }) => {
    test.skip(noTelefone(), 'O telefone tem o teste dele')
    await reiniciar()
    await page.setViewportSize({ width: 1280, height: 620 })
    await page.goto('/entrar?parado=1')
    expect(await fimDaFolha(page, 'Entrar no Sanduleak')).toBeLessThanOrEqual(620)
    await expect(page.getByRole('button', { name: 'Pedir o link' })).toBeInViewport({ ratio: 1 })

    await pedirNaTela(page, 'iolanda@quintal.example', '(00) 90000-0001')
    await expect(page.getByRole('heading', { name: 'Abra o link no seu e-mail' })).toBeVisible()
    expect(await fimDaFolha(page, 'Abra o link no seu e-mail')).toBeLessThanOrEqual(620)

    const { link } = await pedirLinkDeEntrada('medica')
    await page.goto(comoAberto(link, true))
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Digite o código do SMS' })).toBeVisible()
    expect(await fimDaFolha(page, 'Digite o código do SMS')).toBeLessThanOrEqual(620)
    expect(await page.evaluate(() => window.scrollY)).toBe(0)
  })

  test('no telefone pequeno (360 x 640): o primeiro campo e o botão principal à vista', async ({ page }) => {
    test.skip(!noTelefone(), 'Só no telefone')
    await reiniciar()
    await page.setViewportSize({ width: 360, height: 640 })
    await page.goto('/entrar?parado=1')
    await expect(page.getByLabel('E-mail')).toBeInViewport({ ratio: 1 })
    await expect(page.getByRole('button', { name: 'Pedir o link' })).toBeInViewport({ ratio: 1 })

    const { link } = await pedirLinkDeEntrada('medica')
    await page.goto(comoAberto(link, true))
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Digite o código do SMS' })).toBeVisible()
    await expect(page.getByRole('textbox', { name: 'Código' })).toBeInViewport({ ratio: 1 })
    await expect(page.getByRole('button', { name: 'Entrar', exact: true })).toBeInViewport({ ratio: 1 })
  })

  test('a palavra da marca tem a largura da pipa e fica em cima dela, no mesmo eixo', async ({ page }) => {
    await page.goto('/entrar?parado=1')
    const desenhoDaPalavra = page.getByRole('img', { name: 'Sanduleak' }).first()
    const desenhoDaPipa = page.locator('[data-ponta-do-fio]').first()
    await expect(desenhoDaPalavra).toBeVisible()
    await expect(desenhoDaPipa).toBeVisible()
    const palavra = await desenhoDaPalavra.boundingBox()
    const pipa = await desenhoDaPipa.boundingBox()
    if (!palavra || !pipa) throw new Error('A marca não apareceu')
    // O meio das duas no mesmo x; no computador, as duas bordas alinhadas.
    expect(Math.abs(palavra.x + palavra.width / 2 - (pipa.x + pipa.width / 2))).toBeLessThanOrEqual(1)
    if (!noTelefone()) expect(Math.abs(palavra.width - pipa.width)).toBeLessThanOrEqual(1)
    expect(palavra.y + palavra.height).toBeLessThan(pipa.y)
  })
})

test.describe('crianças', () => {
  test('quem tem uma criança só vai direto para ela', async ({ page }) => {
    await reiniciar()
    await entrarComo(page, 'familia', '/criancas')
    await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
  })

  test('com muitas crianças, o campo filtra pelo nome', async ({ page, semProblemaDeAcessibilidade }) => {
    await reiniciar()
    await trocarALista(page, (itens) => [...itens, ...MAIS_SEIS])
    await entrarComo(page, 'medica', '/criancas')
    await expect(page.getByText('Você acompanha 14 crianças.', { exact: false })).toBeVisible()
    const lista = page.getByRole('list', { name: 'Crianças' })
    await expect(lista.getByRole('link')).toHaveCount(14)
    await expect(lista.getByRole('link').nth(2)).toContainText('Gaspar Ilvedo Montasso')
    await semProblemaDeAcessibilidade()

    const procurar = page.getByLabel('Procurar pelo nome')
    // No computador a busca abre com o foco; no telefone não, para o teclado não cobrir a lista.
    if (noTelefone()) await expect(procurar).not.toBeFocused()
    else await expect(procurar).toBeFocused()
    await procurar.fill('candido')
    await expect(lista.getByRole('link')).toHaveCount(1)
    await expect(lista.getByRole('link')).toContainText('Cândido Belmar Ostrelo')
    await procurar.fill('zzz')
    await expect(lista.getByRole('link')).toHaveCount(0)
    await expect(page.getByText('Nenhuma criança com esse nome.')).toBeVisible()
    // "ben" e Enter abre a primeira com esse nome, sem rolar a lista.
    await procurar.fill('ben')
    await procurar.press('Enter')
    await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
  })

  test('o título da aba diz a tela; o nome da criança só para quem pode ver nomes', async ({ page }) => {
    await reiniciar()
    await entrarComo(page, 'familia', `/c/${CRIANCA.childId}/exames`)
    await expect(page).toHaveTitle('Benício: Exames | Sanduleak')
    await entrarComo(page, 'profissional', `/c/${CRIANCA.childId}`)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Benício Pedrassi Ervedal/)
    // Nível essencial: sem o nome da criança no título (o histórico do navegador guarda o título).
    await expect(page).toHaveTitle('Linha do tempo | Sanduleak')
  })

  test('ao trocar de tela dentro da casa da criança, o foco não volta para o alto da página', async ({ page }) => {
    test.skip(noTelefone(), 'Teclado do computador')
    await reiniciar()
    await entrarComo(page, 'medica', `/c/${CRIANCA.childId}`)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Benício Pedrassi Ervedal/)
    // "Enviar documento" fica no topo grande, que dá lugar ao topo da tarefa: o link some com a tela de antes.
    await page.getByRole('link', { name: 'Enviar documento' }).first().focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/enviar$/)
    // O link que tinha o foco sumiu com a tela de antes: o foco vai ao conteúdo, não fica perdido no corpo da página.
    await expect.poll(() => page.evaluate(() => document.activeElement?.tagName ?? 'nada')).not.toBe('BODY')
  })

  test('conta nova cria o histórico e fica aguardando o time', async ({ page, semProblemaDeAcessibilidade }) => {
    await reiniciar()
    await entrarComo(page, 'nova', '/criancas')
    await expect(page.getByRole('heading', { level: 1, name: /Esta conta ainda não tem/ })).toBeVisible()
    await semProblemaDeAcessibilidade()
    await page.getByRole('link', { name: 'Criar o histórico' }).click()
    await expect(page).toHaveURL(/\/criar$/)
    await expect(page.getByRole('heading', { level: 1, name: /Criar o histórico/ })).toBeVisible()

    // Sem nada preenchido o envio não sai: no computador diz o que falta; no telefone o botão espera.
    if (!noTelefone()) {
      await page.getByRole('button', { name: 'Enviar para o time conferir' }).click()
      await expect(page.getByText('Escreva o nome completo da criança.')).toBeVisible()
      await expect(page.getByLabel('Nome completo')).toBeFocused()
    } else {
      await expect(page.getByRole('button', { name: /Enviar para conferir/ })).toBeDisabled()
    }

    await page.getByLabel('Nome completo').fill('Aurora Belmonte Quintela')
    await page.getByLabel('Data de nascimento').pressSequentially('31082017')
    await expect(page.getByLabel('Data de nascimento')).toHaveValue('31/08/2017')
    const [certidao, documento] = [page.locator('input[type=file]').nth(0), page.locator('input[type=file]').nth(1)]
    await certidao.setInputFiles({ name: 'foto.heic', mimeType: 'image/heic', buffer: Buffer.from('nada') })
    await expect(page.getByText('Este arquivo não é PDF, JPG nem PNG. Escolha outro.')).toBeVisible()
    await certidao.setInputFiles(arquivo('certidao-ficticia.pdf', 'pdf', 1_258_291))
    await documento.setInputFiles(arquivo('documento-ficticio.jpg', 'jpg', 860_160))
    await expect(page.getByText('certidao-ficticia.pdf')).toBeVisible()
    await expect(page.getByText('1,2 MB')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Trocar o arquivo do seu documento' })).toBeVisible()
    await semProblemaDeAcessibilidade()

    await page.getByRole('button', { name: noTelefone() ? /Enviar para conferir/ : 'Enviar para o time conferir' }).click()
    await expect(page).toHaveURL(/\/aguardando\/[0-9a-f-]{36}$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Aurora Belmonte Quintela' })).toBeVisible()
    await expect(page.getByRole('heading', { level: 2, name: 'O time está conferindo o vínculo' })).toBeVisible()
    await semProblemaDeAcessibilidade()
  })

  test('o vínculo aprovado acende a estrela e abre a linha do tempo; o recusado pede um pedido novo', async ({ page, semProblemaDeAcessibilidade }) => {
    await reiniciar()
    let vinculo: 'aprovado' | 'recusado' = 'aprovado'
    await trocarALista(page, () => [vinculoDaFamilia(vinculo)])
    await entrarComo(page, 'nova', `/aguardando/${HISTORICO_PEDIDO}`)
    await expect(page.getByRole('heading', { level: 2, name: 'O histórico está aberto' })).toBeVisible()
    await expect(page.getByRole('link', { name: 'Abrir a linha do tempo' })).toHaveAttribute('href', `/c/${HISTORICO_PEDIDO}`)
    await semProblemaDeAcessibilidade()

    vinculo = 'recusado'
    await page.reload()
    await expect(page.getByRole('heading', { level: 2, name: 'O vínculo não foi aprovado' })).toBeVisible()
    await page.getByRole('link', { name: 'Fazer um pedido novo' }).click()
    await expect(page).toHaveURL(/\/criar$/)
  })

  test('sair: "Voltar" leva de volta, e "Sair" fecha só este navegador', async ({ page, semProblemaDeAcessibilidade }) => {
    await reiniciar()
    await entrarComo(page, 'medica', '/criancas')
    await page.getByRole('link', { name: 'Sair' }).click()
    await expect(page).toHaveURL(/\/sair$/)
    await expect(page.getByRole('heading', { level: 1, name: noTelefone() ? 'Sair neste celular?' : 'Sair neste computador?' })).toBeVisible()
    await semProblemaDeAcessibilidade()
    await page.getByRole('button', { name: 'Voltar' }).click()
    await expect(page).toHaveURL(/\/criancas$/)

    await page.getByRole('link', { name: 'Sair' }).click()
    await page.getByRole('button', { name: 'Sair', exact: true }).click()
    await expect(page).toHaveURL(/\/entrar$/)
    await page.goto('/criancas')
    await expect(page).toHaveURL(/\/entrar$/)
  })

  test('a folha "Conta" do telefone leva às crianças e a sair', async ({ page }) => {
    test.skip(!noTelefone(), 'A folha "Conta" só existe no telefone')
    await reiniciar()
    await entrarComo(page, 'medica', `/c/${CRIANCA.childId}`)
    await page.getByRole('button', { name: 'Conta' }).click()
    await page.getByRole('dialog').getByRole('link', { name: /Crianças/ }).click()
    await expect(page).toHaveURL(/\/criancas$/)
    await page.goto(`/c/${CRIANCA.childId}`)
    await page.getByRole('button', { name: 'Conta' }).click()
    await page.getByRole('dialog').getByRole('link', { name: /Sair/ }).click()
    await expect(page).toHaveURL(/\/sair$/)
    await page.getByRole('button', { name: 'Voltar' }).click()
    await expect(page).toHaveURL(new RegExp(`/c/${CRIANCA.childId}$`))
  })
})

test.describe('capturas, para olhar ao lado da maquete', () => {
  test.skip(!PASTA_DAS_CAPTURAS, 'Só com CAPTURAS_60=<pasta>')

  test('cada estado de 60-entrar', async ({ page }) => {
    test.setTimeout(240_000)
    const sufixo = noTelefone() ? 't' : 'c'
    const foto = async (nome: string) => {
      // O ponteiro sai de cima do botão clicado: a captura mostra o botão parado, como a maquete.
      await page.mouse.move(1, 1)
      await page.waitForTimeout(400)
      await page.screenshot({ path: `${PASTA_DAS_CAPTURAS}/${nome}-${sufixo}.png` })
    }
    const parado = (caminho: string) => `${caminho}${caminho.includes('?') ? '&' : '?'}parado=1`

    await reiniciar()
    await page.goto(parado('/entrar'))
    await page.getByLabel('E-mail').fill(noTelefone() ? 'ervedal@familia.example' : 'iolanda@quintal.example')
    await page.getByLabel('Celular, com DDD').fill(noTelefone() ? '(00) 90000-0002' : '(00) 90000-0001')
    await page.getByLabel('Celular, com DDD').focus()
    await foto('entrar')
    await page.getByRole('button', { name: 'Pedir o link' }).click()
    await expect(page.getByRole('heading', { name: 'Abra o link no seu e-mail' })).toBeVisible()
    await page.getByRole('heading', { name: 'Abra o link no seu e-mail' }).blur()
    await foto('enviado')

    await page.route('**/api/v1/auth/link', responderMuitosPedidos)
    await page.goto(parado('/entrar'))
    await page.getByLabel('E-mail').fill('iolanda@quintal.example')
    await page.getByLabel('Celular, com DDD').fill('(00) 90000-0001')
    await page.getByRole('button', { name: 'Pedir o link' }).click()
    await expect(page.getByRole('alert')).toBeVisible()
    await page.getByRole('button', { name: 'Pedir o link' }).blur()
    await foto('muitos-pedidos')
    await page.unroute('**/api/v1/auth/link')

    const { link } = await pedirLinkDeEntrada('medica')
    await page.goto(comoAberto(link, true))
    await foto('link')
    const desde = new Date(Date.now() - 1000)
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    const certo = await codigoDoSms('medica', desde)
    await page.getByRole('textbox', { name: 'Código' }).fill(certo)
    await foto('codigo')
    await page.getByRole('textbox', { name: 'Código' }).fill(certo.slice(0, 5) + String((Number(certo[5]) + 1) % 10))
    await page.getByRole('button', { name: 'Entrar', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText('não confere')
    await page.getByRole('textbox', { name: 'Código' }).blur()
    await foto('codigo-erro')

    await page.goto(parado('/entrar/link'))
    await foto('vencido')

    await entrarComo(page, 'medica', parado('/criancas'))
    await expect(page.getByRole('heading', { name: 'Escolha a criança' })).toBeVisible()
    await foto('criancas')
    await entrarComo(page, 'medica', parado('/sair'))
    await foto('sair')
    if (noTelefone()) {
      await entrarComo(page, 'medica', parado(`/c/${CRIANCA.childId}`))
      await page.getByRole('button', { name: 'Conta' }).click()
      await foto('conta')
    }

    await trocarALista(page, (itens) => [...itens, ...MAIS_SEIS])
    await entrarComo(page, 'medica', parado('/criancas'))
    await expect(page.getByText(/Você acompanha 14/)).toBeVisible()
    await page.locator('#lista-de-criancas').evaluate((lista) => lista.parentElement?.scrollTo(0, 99_999))
    await foto('criancas-muitas')
    await page.unroute(LISTA_DE_CRIANCAS)

    await entrarComo(page, 'nova', parado('/criancas'))
    await foto('uma')
    await page.getByRole('link', { name: 'Criar o histórico' }).click()
    await page.getByLabel('Nome completo').fill('Benício Pedrassi Ervedal')
    await page.getByLabel('Data de nascimento').fill('31082017')
    await page.locator('input[type=file]').nth(0).setInputFiles(arquivo('certidao-ficticia.pdf', 'pdf', 1_258_291))
    if (!noTelefone()) await page.locator('input[type=file]').nth(1).setInputFiles(arquivo('documento-ficticio.jpg', 'jpg', 860_160))
    await page.getByLabel('Data de nascimento').blur()
    await foto('criar')
    if (noTelefone()) await page.locator('input[type=file]').nth(1).setInputFiles(arquivo('documento-ficticio.jpg', 'jpg', 860_160))
    await page.getByRole('button', { name: /Enviar para/ }).click()
    await expect(page.getByRole('heading', { name: 'O time está conferindo o vínculo' })).toBeVisible()
    await page.goto(parado(new URL(page.url()).pathname))
    await foto('aguardando')

    for (const vinculo of ['aprovado', 'recusado'] as const) {
      await page.unroute(LISTA_DE_CRIANCAS)
      await trocarALista(page, () => [vinculoDaFamilia(vinculo)])
      await page.goto(parado(`/aguardando/${HISTORICO_PEDIDO}`))
      await expect(page.getByRole('heading', { level: 1, name: 'Benício Pedrassi Ervedal' })).toBeVisible()
      await foto(vinculo)
    }
    await page.unroute(LISTA_DE_CRIANCAS)

    await reiniciar({ estado: 'vazio' })
    await entrarComo(page, 'escola', parado('/criancas'))
    await foto('uma-escola')
  })
})
