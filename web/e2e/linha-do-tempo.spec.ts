// A linha do tempo, a casa da criança (maquetes/30-linha-do-tempo.html), contra o servidor falso, no computador e no
// telefone: a médica com o laudo que espera por ela, o registro aberto e a volta; a mãe e o cartão "Sobre a criança";
// o nível essencial; a falha ao carregar; o histórico longo. Com CAPTURAS=<pasta>, cada estado vira um PNG com o
// código do quadro da maquete (cheia-c, registro-t...), para olhar ao lado dela.
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import type { Locator, Page, Route, TestInfo } from '@playwright/test'
import { criarLaudo, reiniciar } from './apoio/duplo.ts'
import { CRIANCA, IDS_DO_ESTADO_BASE, PESSOAS, codigoDoSms, entrarComo } from './apoio/entrar.ts'
import { expect, test } from './apoio/teste.ts'

const backReal = process.env.E2E_BACK_REAL === '1'
const filho = CRIANCA.childId
const casa = `/c/${filho}`
const ROTA_DA_LINHA = /\/api\/v1\/children\/[^/]+\/timeline(\?|$)/
/**
 * O link do laudo que a pessoa enviou, na linha do alto: "hoje", ou a data, quando o laudo pronto (enviado 10 minutos
 * antes) caiu no dia anterior, perto da meia-noite.
 */
const ENVIADO_POR_VOCE = /^o que você enviou (hoje|em \d{2}\/\d{2}\/\d{4})$/

/** As cores dos tokens (src/estilo/gerado/tokens.css), como o navegador as devolve. */
const COR = {
  linhaCampo: 'rgb(194, 206, 205)',
  tinta: 'rgb(14, 47, 51)',
  tinta2: 'rgb(64, 89, 92)',
  forte: 'rgb(20, 122, 110)',
  escuro: 'rgb(14, 47, 51)',
  campo: 'rgb(229, 235, 235)',
  branco: 'rgb(255, 255, 255)',
} as const

/** Uma propriedade do estilo calculado de um elemento (ou do pseudo-elemento dele). */
function estilo(alvo: Locator, propriedade: string, pseudo: string | null = null): Promise<string> {
  return alvo.evaluate((no, [p, ps]) => getComputedStyle(no, ps).getPropertyValue(p), [propriedade, pseudo] as const)
}

/**
 * Troca cada item da linha do tempo antes de chegar à tela, para imitar o que um back manda ou deixa de mandar
 * (a lista de conferências, a situação do documento, a contagem de valores).
 */
async function trocarItensDaLinha(page: Page, trocar: (item: Record<string, unknown>) => void): Promise<void> {
  await page.route(ROTA_DA_LINHA, async (rota: Route) => {
    const resposta = await rota.fetch()
    const corpo = (await resposta.json()) as { items: Record<string, unknown>[] }
    for (const item of corpo.items) trocar(item)
    await rota.fulfill({ response: resposta, json: corpo })
  })
}

test.beforeEach(() => {
  test.skip(backReal, 'Usa as contas e as rotas de controle do servidor falso')
})

function noTelefone(info: TestInfo): boolean {
  return info.project.name === 'telefone'
}

/** Guarda a tela como está, com o código do quadro da maquete. Só com CAPTURAS. */
async function capturar(page: Page, info: TestInfo, quadro: string): Promise<void> {
  const pasta = process.env.CAPTURAS
  if (!pasta) return
  mkdirSync(pasta, { recursive: true })
  await page.evaluate(() => document.fonts.ready)
  await page.screenshot({ path: join(pasta, `${quadro}-${noTelefone(info) ? 't' : 'c'}.png`) })
}

/** Abre a casa do Benício como a pessoa, com tudo parado (o fio inteiro, o nome em foco). */
async function abrirComo(page: Page, pessoa: Parameters<typeof entrarComo>[1], caminho = casa): Promise<void> {
  await entrarComo(page, pessoa, `${caminho}?parado=1`)
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Benício Pedrassi Ervedal')
}

test('a médica vê o laudo que espera por ela, vai até ele, abre um registro conferido e volta', async ({ page, semProblemaDeAcessibilidade }, info) => {
  await reiniciar()
  const { documentId } = await criarLaudo({ cenario: 'cena', pessoa: 'medica' })
  await abrirComo(page, 'medica')

  const espera = page.locator('#espera')
  await expect(espera).toContainText('2 laudos esperam você conferir')
  const daVez = page.locator(`#reg-${documentId}`)
  await expect(daVez.getByRole('heading', { level: 3 })).toHaveText('Laudo de exames, Laboratório Quelvara')
  await expect(daVez.getByRole('link', { name: 'Conferir 2 valores' })).toBeVisible()
  const outubro = page.locator(`#reg-${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}`)
  await expect(outubro).toContainText('ainda sem conferência do médico')
  await expect(outubro.getByRole('link', { name: 'Conferir também' })).toBeVisible()
  // O registro à mão fica só com o ponto; o laudo que ela pode abrir leva a miniatura (desenho, fora do leitor).
  await expect(page.locator(`#reg-${IDS_DO_ESTADO_BASE.documentoDaFonoaudiologia} img`)).toHaveCount(0)
  await expect(page.locator(`#reg-${IDS_DO_ESTADO_BASE.documentoDaLumeral} img`)).toHaveCount(1)
  // A linha do tempo nunca mostra valor de exame.
  await expect(page.locator('main')).not.toContainText(/\d+(,\d+)?\s?(%|mg\/dL|g\/dL)/)
  await capturar(page, info, noTelefone(info) ? 'medica' : 'cheia')
  await semProblemaDeAcessibilidade()

  // A linha do alto leva até o laudo, com o foco nele.
  await espera.getByRole('link', { name: ENVIADO_POR_VOCE }).click()
  await expect(daVez).toBeFocused()
  await daVez.getByRole('link', { name: 'Conferir 2 valores' }).click()
  await expect(page).toHaveURL(new RegExp(`/c/${filho}/laudo/${documentId}$`))
  await page.goBack()

  // O título abre o registro conferido.
  await page.locator(`#reg-${IDS_DO_ESTADO_BASE.documentoDaLumeral}`).getByRole('link', { name: /Lumeral/ }).click()
  await expect(page).toHaveURL(new RegExp(`/c/${filho}/registro/${IDS_DO_ESTADO_BASE.documentoDaLumeral}$`))
  await expect(page.getByRole('heading', { level: 2, name: /Lumeral/ })).toBeVisible()
  await expect(page.getByText('Enviado em 26/11/2026')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Ver os exames' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Baixar a cópia' })).toBeVisible()
  await expect(page.getByRole('img', { name: /página 1, como foi guardado/ })).toBeVisible()
  await capturar(page, info, noTelefone(info) ? 'registro-medica' : 'registro')
  await semProblemaDeAcessibilidade()

  // Baixar a cópia pede o código do dia: o SMS chega e a folha confirma e baixa.
  const desde = new Date(Date.now() - 1000)
  await page.getByRole('button', { name: 'Baixar a cópia' }).click()
  const folha = page.getByRole('dialog', { name: 'Baixar a cópia do laudo' })
  await expect(folha).toBeVisible()
  await folha.getByRole('textbox', { name: 'Código do SMS' }).fill(await codigoDoSms('medica', desde))
  const [arquivo] = await Promise.all([page.waitForEvent('download'), folha.getByRole('button', { name: 'Confirmar e baixar' }).click()])
  expect(arquivo.suggestedFilename()).toMatch(/^laudo-.+\.pdf$/)
  await expect(folha).toBeHidden()

  await page.getByRole('link', { name: noTelefone(info) ? 'Voltar' : 'Voltar à linha do tempo' }).click()
  await expect(page).toHaveURL(new RegExp(`${casa}$`))
  await expect(page.locator('#espera')).toContainText('2 laudos esperam você conferir')
})

test('a médica filtra pela constelação e abre o registro à mão, que não abre a página', async ({ page }, info) => {
  test.skip(noTelefone(info), 'O filtro e o registro à mão têm quadro só no computador')
  await reiniciar()
  await criarLaudo({ cenario: 'cena', pessoa: 'medica' })
  await abrirComo(page, 'medica')

  await page.getByRole('group', { name: 'Quem cuida' }).getByRole('button', { name: /Família/ }).click()
  await expect(page.getByText('Só o que a família enviou: 2 de 5 registros')).toBeVisible()
  await expect(page.locator('[id^="reg-"]')).toHaveCount(2)
  await capturar(page, info, 'filtro')
  await page.getByRole('button', { name: 'Ver todos os registros' }).click()
  await expect(page.locator('[id^="reg-"]')).toHaveCount(5)

  await page.getByRole('link', { name: 'Relatório de fonoaudiologia' }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'A página não abre para a sua conta' })).toBeVisible()
  await expect(page.locator('main')).not.toContainText(/peça à família|liberar/)
  await expect(page.getByText('Data do documento: 05/09/2025, informada por Taíssa Moreira Valente.')).toBeVisible()
  await capturar(page, info, 'manual')
})

test('a mãe vê a visão dela e escreve o "Sobre a criança"', async ({ page, semProblemaDeAcessibilidade }, info) => {
  await reiniciar()
  const { documentId } = await criarLaudo({ cenario: 'cena', pessoa: 'familia' })
  await abrirComo(page, 'familia')

  const espera = page.locator('#espera')
  await expect(espera).toContainText('1 laudo espera você conferir')
  await expect(page.locator(`#reg-${documentId}`).getByRole('link', { name: 'Conferir 2 valores' })).toBeVisible()
  const outubro = page.locator(`#reg-${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}`)
  await expect(outubro).toContainText('Enviado por você em 19/10/2023, ainda sem conferência do médico.')
  // Rodada 3: o laudo que a família enviou e conferiu leva "Conferido" também para a família, mesmo sem o médico.
  await expect(outubro.getByText('Enviado pela família', { exact: true })).toBeVisible()
  await expect(outubro.getByText('Conferido', { exact: true })).toBeVisible()
  await expect(page.locator(`#reg-${IDS_DO_ESTADO_BASE.documentoAntigoDeAbril}`)).toContainText(
    'Conferido pela família e por Dra. Iolanda Ferraz Quintal.',
  )
  await expect(page.getByRole('heading', { name: 'Observações da escola' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Baixar a linha do tempo em PDF' })).toBeVisible()
  await capturar(page, info, noTelefone(info) ? 'cheia' : 'familia')
  await semProblemaDeAcessibilidade()

  // "Ir até ele" (telefone) ou o link do laudo (computador) leva até o registro que espera por ela.
  await espera.getByRole('link', { name: noTelefone(info) ? 'Ir até ele' : ENVIADO_POR_VOCE }).click()
  await expect(page.locator(`#reg-${documentId}`)).toBeFocused()

  await page.getByRole('link', { name: 'Atualizar o cartão Sobre a criança' }).click()
  await expect(page).toHaveURL(new RegExp(`${casa}/sobre$`))
  const campo = page.getByRole('textbox', { name: noTelefone(info) ? 'O que ajuda a cuidar de Benício' : 'Texto do cartão' })
  await expect(campo).toHaveValue(/^Comunicação: Frases curtas, com apoio visual\./)
  // No computador o campo já abre com o foco (no telefone não: o teclado cobriria a tela).
  if (noTelefone(info)) await expect(campo).not.toBeFocused()
  else await expect(campo).toBeFocused()
  await campo.fill(
    noTelefone(info)
      ? 'Comunicação: Frases curtas, com apoio visual.\nO que acalma: \nNuma crise: \nRestrição alimentar: '
      : 'Comunicação: Frases curtas, com apoio visual.\nO que acalma: Fone abafador e um canto calmo.\nNuma crise: \nRestrição alimentar: ',
  )
  await capturar(page, info, 'sobre-editar')
  await semProblemaDeAcessibilidade()

  await campo.fill('Comunicação: frases curtas, com apoio visual.\nO que acalma: música baixa.\nNuma crise: ')
  // No computador, Ctrl+Enter guarda (no texto longo, o Enter sozinho é a linha nova); no telefone, o botão da doca.
  if (noTelefone(info)) await page.getByRole('button', { name: 'Guardar' }).click()
  else await campo.press('Control+Enter')
  await expect(page).toHaveURL(new RegExp(`${casa}$`))
  const cartao = page.getByRole('region', { name: 'Sobre a criança' })
  // O cartão mostra cada linha como frase, com a primeira letra em maiúscula (o mesmo da tela da escola).
  await expect(cartao).toContainText('Música baixa')
  await expect(cartao).not.toContainText('Numa crise')
  // E diz que guardou, no lugar dele, com o foco ali (o leitor de tela lê a frase).
  const guardado = cartao.getByRole('status')
  await expect(guardado).toHaveText(/^Guardado às \d{1,2}h\d{2}\.$/)
  await expect(guardado).toBeFocused()
  // A tela de escrever saiu do histórico: voltar não reabre o formulário.
  await page.goBack()
  await expect(page).not.toHaveURL(new RegExp(`${casa}/sobre$`))
})

test('a mãe abre um laudo conferido no telefone', async ({ page }, info) => {
  test.skip(!noTelefone(info), 'Quadro só do telefone')
  await reiniciar()
  await abrirComo(page, 'familia', `${casa}/registro/${IDS_DO_ESTADO_BASE.documentoDaLumeral}`)
  await expect(page.getByRole('heading', { level: 2, name: /Lumeral/ })).toBeVisible()
  await expect(page.getByRole('img', { name: /página 1, como foi guardado/ })).toBeVisible()
  await capturar(page, info, 'registro')
})

test('o nível essencial vê só o que enviou, sem nomes e sem Exames', async ({ page, semProblemaDeAcessibilidade }, info) => {
  await reiniciar()
  await abrirComo(page, 'profissional')
  await expect(page.locator('[id^="reg-"]')).toHaveCount(1)
  await expect(page.locator(`#reg-${IDS_DO_ESTADO_BASE.documentoDaFonoaudiologia}`)).toContainText('Enviado por você em')
  await expect(page.getByText('1 registro, enviado por você')).toBeAttached()
  await expect(page.getByRole('heading', { name: 'Exames' })).toHaveCount(0)
  // Uma seção só: sem navegação, nem no topo nem na doca.
  await expect(page.getByRole('navigation', { name: 'Seções' })).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Exames' })).toHaveCount(0)
  const quemCuida = page.getByRole('group', { name: 'Quem cuida' })
  await expect(quemCuida.getByRole('button')).toHaveCount(0)
  // Sem nome nem texto de pessoa: só os grupos, com "Você" na estrela dela.
  await expect(quemCuida).not.toContainText('Iolanda')
  await expect(quemCuida).not.toContainText('Alguém')
  await expect(quemCuida).not.toContainText('Responsável')
  await expect(page.getByRole('heading', { name: 'Avisos para você' })).toBeVisible()
  await capturar(page, info, 'essencial')
  await semProblemaDeAcessibilidade()
})

test('a falha ao carregar diz o que houve e "Tentar de novo" traz a lista', async ({ page, semProblemaDeAcessibilidade }, info) => {
  await reiniciar()
  let falhar = true
  await page.route(ROTA_DA_LINHA, (rota) =>
    falhar ? rota.fulfill({ status: 500, contentType: 'application/problem+json', body: '{"status":500}' }) : rota.continue(),
  )
  await abrirComo(page, 'medica')
  await expect(page.getByRole('heading', { name: 'Não deu para buscar a linha do tempo' })).toBeVisible()
  await expect(page.getByText('O histórico de Benício continua guardado.', { exact: false })).toBeVisible()
  await capturar(page, info, 'erro')
  await semProblemaDeAcessibilidade()

  falhar = false
  await page.getByRole('button', { name: 'Tentar de novo' }).click()
  await expect(page.locator('#espera')).toContainText('1 laudo da família espera você conferir também')
})

test('carregando: o fio desce até um ponto, sem esqueleto', async ({ page }, info) => {
  test.skip(noTelefone(info), 'Quadro só do computador')
  await reiniciar()
  let soltar: () => void = () => undefined
  const solta = new Promise<void>((pronto) => {
    soltar = pronto
  })
  await page.route(ROTA_DA_LINHA, async (rota) => {
    await solta
    await rota.continue()
  })
  await abrirComo(page, 'medica')
  await expect(page.getByRole('status').filter({ hasText: 'Buscando os registros de Benício' })).toBeVisible()
  await capturar(page, info, 'carregando')
  soltar()
  await expect(page.locator('#espera')).toBeVisible()
})

test('primeiro uso: o fio chega a um ponto só, com "Enviar o primeiro documento"', async ({ page, semProblemaDeAcessibilidade }, info) => {
  await reiniciar()
  const vazio = (corpo: unknown) => ({ status: 200, contentType: 'application/json', body: JSON.stringify(corpo) })
  await page.route(ROTA_DA_LINHA, (rota) => rota.fulfill(vazio({ items: [], nextCursor: null })))
  await page.route(/\/children\/[^/]+\/about$/, (rota) => rota.fulfill(vazio({ conteudo: null })))
  await page.route(/\/children\/[^/]+\/exams$/, (rota) => rota.fulfill(vazio({ items: [] })))
  await page.route(/\/children\/[^/]+\/school$/, (rota) => rota.fulfill(vazio({ sobre: null, alertas: [], observacoes: [] })))
  await page.route(/\/children\/[^/]+\/people$/, (rota) =>
    rota.fulfill(
      vazio({
        items: [
          {
            userId: PESSOAS.familia.userId,
            nome: null,
            tipoDeConta: 'responsavel',
            papel: 'responsavel',
            nivel: null,
            conselho: null,
            verificado: false,
            ativo: true,
            eu: true,
          },
        ],
      }),
    ),
  )
  await abrirComo(page, 'familia')
  await expect(page.getByRole('heading', { name: 'A linha do tempo de Benício começa aqui' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Enviar o primeiro documento' })).toBeVisible()
  // Um botão principal por tela: o "Enviar documento" do topo (e da doca) some, porque a tela já tem o dela.
  await expect(page.getByRole('link', { name: 'Enviar documento', exact: true })).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Escrever o cartão' })).toBeVisible()
  await capturar(page, info, 'vazia')
  await semProblemaDeAcessibilidade()

  // Na primeira vez, o campo vem com as linhas sugeridas, e a prévia não mostra título sem texto.
  await page.getByRole('link', { name: 'Escrever o cartão' }).click()
  const campo = page.getByRole('textbox', { name: noTelefone(info) ? 'O que ajuda a cuidar de Benício' : 'Texto do cartão' })
  await expect(campo).toHaveValue(['Comunicação: ', 'O que acalma: ', 'Numa crise: ', 'Restrição alimentar: '].join('\n'))
  if (!noTelefone(info)) await expect(page.getByText('Nada escrito ainda. Cada linha com texto aparece aqui.')).toBeVisible()
  await page.getByRole('button', { name: 'Guardar' }).click()
  await expect(page.getByText('Escreva pelo menos uma linha com texto depois do título.')).toBeVisible()
})

test('o laudo recusado fica no lugar dele, só para quem enviou, com o motivo, sem tomar o ponto aceso nem o principal', async ({ page }, info) => {
  await reiniciar()
  // A mãe não tem nada esperando por ela no estado de base: a recusa é a única novidade da tela.
  const { documentId } = await criarLaudo({ cenario: 'recusado', pessoa: 'familia' })
  await abrirComo(page, 'familia')
  const recusado = page.locator(`#reg-${documentId}`)
  await expect(recusado.getByRole('heading', { level: 3, name: /^O PDF que você enviou (hoje|em \d{2}\/\d{2}\/\d{4}) não entrou$/ })).toBeVisible()
  // O motivo e o que fazer (recusa "nao_abriu"), o selo, e que só ela vê.
  await expect(recusado).toContainText('O leitor não conseguiu abrir este PDF.')
  await expect(recusado).toContainText('Só você vê este registro.')
  await expect(recusado.getByText('Não foi lido', { exact: true })).toBeVisible()
  // Estado final que não se descarta: não conta como coisa esperando por ela, e não é o botão principal.
  await expect(page.locator('#espera')).toHaveCount(0)
  const outro = recusado.getByRole('link', { name: 'Enviar outro arquivo' })
  await expect(outro).toHaveAttribute('href', `/c/${filho}/enviar`)
  expect(await estilo(outro, 'background-color')).toBe(COR.branco)
  // O ponto dele não é o aceso (o aceso tem o contorno de 1 px afastado do ponto).
  expect(await estilo(recusado.locator('xpath=./span[1]'), 'outline-style')).toBe('none')
  // O título leva à tela do envio, que mostra a recusa inteira.
  await expect(recusado.locator('h3 a')).toHaveAttribute('href', `/c/${filho}/laudo/${documentId}`)
  await capturar(page, info, 'recusado')

  // Quem não enviou não vê a recusa.
  await abrirComo(page, 'medica')
  await expect(page.locator('#espera')).toBeVisible()
  await expect(page.locator(`#reg-${documentId}`)).toHaveCount(0)
})

test('o laudo da família de hoje espera a médica conferir também', async ({ page }, info) => {
  test.skip(noTelefone(info), 'Quadro só do computador')
  await reiniciar()
  const { documentId } = await criarLaudo({ cenario: 'cena', pessoa: 'familia', ate: 'conferido' })
  await abrirComo(page, 'medica')
  await expect(page.locator('#espera')).toContainText('2 laudos da família esperam você conferir também')
  await expect(page.locator(`#reg-${documentId}`).getByRole('link', { name: 'Conferir também' })).toBeVisible()
  await capturar(page, info, 'pendente')
})

test('com o back da dev, a lista sai pela entrada e o laudo dela, sem saber se a leitura terminou, conta como não confirmado', async ({ page }, info) => {
  test.skip(noTelefone(info), 'Quadro só do computador')
  // Não é objeto literal: o apoio ainda não declara o modo do back (duplo/LEIA.md, "back").
  const dev = { lacunas: false, back: 'dev' }
  await reiniciar(dev)
  const { documentId } = await criarLaudo({ cenario: 'cena', pessoa: 'medica' })
  await abrirComo(page, 'medica')
  await expect(page.getByText('5 registros, do último que entrou ao primeiro')).toBeVisible()
  await expect(page.locator(`#reg-${documentId}`).getByRole('link', { name: 'Abrir para conferir' })).toBeVisible()
  // O back diz que ela pode conferir (o laudo é dela), mas não se a leitura terminou: a linha do alto conta o laudo
  // sem dizer que ele espera ela conferir.
  const espera = page.locator('#espera')
  await expect(espera).toContainText('1 laudo seu ainda não foi confirmado')
  await expect(espera).not.toContainText('espera você conferir')
  await expect(espera.getByRole('link')).toHaveAttribute('href', new RegExp(`#reg-${documentId}$`))
  await capturar(page, info, 'hoje')
})

test('com o back da demonstração, que não diz de quem é o laudo aguardando, a linha do alto não afirma que ele é seu', async ({ page }, info) => {
  test.skip(noTelefone(info), 'Quadro só do computador')
  const demonstracao = { lacunas: false, back: 'demonstracao' }
  await reiniciar(demonstracao)
  const { documentId } = await criarLaudo({ cenario: 'cena', pessoa: 'medica' })
  await abrirComo(page, 'medica')
  // O laudo abre "por tentativa": ao abrir, a tela do laudo diz se ela pode conferir.
  const daVez = page.locator(`#reg-${documentId}`)
  await expect(daVez.getByRole('link', { name: 'Abrir para conferir' })).toBeVisible()
  await expect(daVez).toContainText('Daqui não dá para saber quem enviou')
  await expect(page.locator('#espera')).toHaveCount(0)
  await expect(page.locator('main')).not.toContainText(/laudo seu|espera você conferir/)
})

test('histórico longo: os anos, o topo encolhido e "Ver registros mais antigos"', async ({ page, semProblemaDeAcessibilidade }, info) => {
  await reiniciar()
  for (let i = 0; i < 52; i += 1) await criarLaudo({ cenario: i % 2 === 0 ? 'cena' : 'tudo-certo', pessoa: 'familia', ate: 'conferido' })
  await abrirComo(page, 'familia')
  await expect(page.locator('[id^="reg-"]')).toHaveCount(50)
  const mais = page.getByRole('button', { name: 'Ver registros mais antigos' })
  await expect(mais).toBeVisible()

  if (!noTelefone(info)) {
    // O topo encolhe ao rolar, e a barra de anos leva a cada ano já carregado.
    await page.mouse.wheel(0, 1600)
    const anos = page.getByRole('navigation', { name: 'Ir para o ano' })
    await expect(anos).toBeVisible()
    await anos.getByRole('link', { name: '2024' }).click()
    await expect(page.locator('#ano-2024')).toBeFocused()
  }
  await mais.scrollIntoViewIfNeeded()
  await capturar(page, info, 'rolada')
  await semProblemaDeAcessibilidade()

  await mais.click()
  await expect(page.locator('[id^="reg-"]')).toHaveCount(56)
  await expect(page.getByRole('button', { name: 'Ver registros mais antigos' })).toHaveCount(0)
  await expect(page.locator(':focus')).toHaveAttribute('id', /^reg-/)
})

/** Quanto a página passa do fim do último conteúdo (o respiro do pé). */
async function sobraNoPe(page: Page): Promise<number> {
  return page.evaluate(() => {
    const fim = Math.max(
      ...Array.from(document.querySelectorAll('main *'))
        .map((no) => no.getBoundingClientRect())
        .filter((caixa) => caixa.width > 0 && caixa.height > 0)
        .map((caixa) => caixa.bottom + window.scrollY),
    )
    return document.documentElement.scrollHeight - fim
  })
}

test('a página só rola quando o conteúdo passa da janela, e acaba logo depois dele, também vindo de uma tela mais alta', async ({ page }, info) => {
  test.skip(noTelefone(info), 'No telefone a doca reserva o pé; o computador é onde sobrava tela vazia')
  await reiniciar()
  await page.setViewportSize({ width: 1920, height: 900 })
  await abrirComo(page, 'medica')
  await expect(page.getByRole('heading', { level: 2, name: 'Linha do tempo' })).toBeVisible()
  // Uma barra de rolagem só (revisão de 29/11/2026): a coluna ao lado da lista acompanha a página, sem rolar por
  // dentro. Mais alta que a janela, ela faz a página rolar, e a página acaba logo depois dela. Sem espera fixa: a
  // medida se repete até a moldura acertar o respiro (ou o prazo acabar).
  const rolamPorDentro = () =>
    page.evaluate(
      () =>
        Array.from(document.querySelectorAll('main *')).filter((no) => {
          const estilo = getComputedStyle(no)
          return ['auto', 'scroll'].includes(estilo.overflowY) && no.scrollHeight > no.clientHeight + 1
        }).length,
    )
  // A coluna inteira já chegou (o cartão e os exames): só então a altura da página é a final.
  const colunaPronta = async () => {
    await expect(page.getByRole('region', { name: 'Sobre a criança' })).toBeVisible()
    await expect(page.getByRole('heading', { level: 2, name: 'Exames', exact: true })).toBeVisible()
  }
  await colunaPronta()
  await expect.poll(rolamPorDentro).toBe(0)
  await expect.poll(() => sobraNoPe(page)).toBeLessThanOrEqual(48)

  // Um gráfico, que é mais alto que a janela, e de volta à linha do tempo pela navegação do topo.
  await page.setViewportSize({ width: 1366, height: 650 })
  await abrirComo(page, 'medica', `${casa}/exames/colesterol_total`)
  await expect(page.getByRole('heading', { level: 2, name: 'Colesterol total' })).toBeVisible()
  await expect(page.getByRole('table')).toBeVisible()
  await expect.poll(() => sobraNoPe(page)).toBeLessThanOrEqual(48)
  await page.getByRole('navigation', { name: 'Seções' }).getByRole('link', { name: 'Linha do tempo' }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Linha do tempo' })).toBeVisible()
  await colunaPronta()
  await expect.poll(() => sobraNoPe(page)).toBeLessThanOrEqual(48)
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  await expect.poll(() => sobraNoPe(page)).toBeLessThanOrEqual(48)
})

test('o topo: abas de 40 px com a atual marcada, e "Crianças" e "Sair" da mesma altura, separados do nome', async ({ page }, info) => {
  test.skip(noTelefone(info), 'No telefone a navegação fica na doca')
  await reiniciar()
  await abrirComo(page, 'medica')
  const abas = page.getByRole('navigation', { name: 'Seções' }).first().getByRole('link')
  await expect(abas).toHaveText(['Linha do tempo', 'Exames'])
  await expect(abas.first()).toHaveAttribute('aria-current', 'page')
  for (const aba of await abas.all()) expect((await aba.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(40)
  // A barra de 2 px da aba atual, na cor do texto; a outra aba, sem barra.
  const barra = (indice: number) =>
    abas.nth(indice).evaluate((no) => {
      const estilo = getComputedStyle(no, '::after')
      return { altura: estilo.height, cor: estilo.backgroundColor, texto: getComputedStyle(no).color }
    })
  const atual = await barra(0)
  expect(atual.altura).toBe('2px')
  expect(atual.cor).toBe(atual.texto)
  expect((await barra(1)).cor).toBe('rgba(0, 0, 0, 0)')

  const criancas = await page.getByRole('link', { name: 'Crianças', exact: true }).boundingBox()
  const sair = await page.getByRole('link', { name: 'Sair', exact: true }).boundingBox()
  expect(criancas?.height).toBe(sair?.height)
  expect(sair?.height ?? 0).toBeGreaterThanOrEqual(40)
  // "Só dado fictício" é etiqueta: sem a borda de controle.
  const etiqueta = page.locator('header').getByText('Só dado fictício', { exact: true }).first()
  expect(await etiqueta.evaluate((no) => getComputedStyle(no).borderTopColor)).toBe('rgba(0, 0, 0, 0)')
})

test('sem a lista de quem conferiu, o laudo da família diz "Conferido" e não afirma nada sobre o médico', async ({ page }) => {
  await reiniciar()
  // O back da dev ainda não manda as conferências: tira a lista de cada registro.
  await trocarItensDaLinha(page, (item) => {
    delete item['conferencias']
  })
  await abrirComo(page, 'familia')
  for (const id of [IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro, IDS_DO_ESTADO_BASE.documentoAntigoDeAbril]) {
    const item = page.locator(`#reg-${id}`)
    await expect(item.getByText('Enviado pela família', { exact: true })).toBeVisible()
    await expect(item.getByText('Conferido', { exact: true })).toBeVisible()
    await expect(item).not.toContainText('sem conferência do médico')
    await expect(item).not.toContainText(/Conferido pela família e por/)
  }

  // O registro aberto também não afirma: só que a família conferiu.
  await page.locator(`#reg-${IDS_DO_ESTADO_BASE.documentoAntigoDeAbril} h3 a`).click()
  await expect(page).toHaveURL(new RegExp(`/registro/${IDS_DO_ESTADO_BASE.documentoAntigoDeAbril}$`))
  await expect(page.getByText('conferido pela família', { exact: true })).toBeVisible()
  await expect(page.locator('main')).not.toContainText(/sem conferência do médico|conferido pela família e por/)
})

test('o laudo ainda em leitura não pede conferência, nem quando o back não diz se a leitura terminou', async ({ page }, info) => {
  await reiniciar()
  const { documentId } = await criarLaudo({ cenario: 'preso', pessoa: 'familia' })

  // Com a situação do documento (back corrigido): "Lendo", sem ação, sem contar como coisa esperando por ela.
  await abrirComo(page, 'familia')
  const lendo = page.locator(`#reg-${documentId}`)
  await expect(lendo.getByText('Lendo', { exact: true })).toBeVisible()
  await expect(lendo).toContainText('O leitor está lendo.')
  await expect(lendo.getByRole('link', { name: /^(Conferir|Abrir)/ })).toHaveCount(0)
  await expect(page.locator('#espera')).toHaveCount(0)
  await expect(lendo.locator('h3 a')).toHaveAttribute('href', `/c/${filho}/laudo/${documentId}`)

  // Como o back da dev: "pode conferir" na linha, sem a situação do documento nem a contagem de valores.
  await trocarItensDaLinha(page, (item) => {
    delete item['statusDoDocumento']
    delete item['itensAConferir']
    if (item['documentId'] === documentId) item['podeConferir'] = true
  })
  await page.reload()
  const talvezLendo = page.locator(`#reg-${documentId}`)
  await expect(talvezLendo.getByRole('link', { name: 'Abrir para conferir' })).toBeVisible()
  // No computador a folha da vez diz o que pede ao lado do selo; no telefone ela não tem essa linha (maquete lista-t):
  // quem diz é o botão, "Abrir para conferir", em vez de um "Conferir" que a leitura talvez ainda não permita.
  if (!noTelefone(info)) await expect(talvezLendo).toContainText('Ao abrir, você vê se a leitura terminou e o que falta conferir.')
  await expect(page.getByRole('link', { name: /^Conferir (o laudo|\d+ valor)/ })).toHaveCount(0)
  await expect(page.locator('main')).not.toContainText('Falta você confirmar o laudo')
  // A linha do alto conta o laudo dela sem dizer que ele espera ela conferir: é verdade com a leitura terminada ou não.
  await expect(page.locator('#espera')).toContainText('1 laudo seu ainda não foi confirmado')
  await expect(page.locator('#espera')).not.toContainText('espera você conferir')

  // O registro aberto pergunta ao documento, que diz "lendo": nenhum pedido de conferência.
  await page.goto(`${casa}/registro/${documentId}?parado=1`)
  await expect(page.getByText('O leitor está lendo', { exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: /^(Conferir|Abrir para conferir)/ })).toHaveCount(0)
})

test('o laudo já conferido abre o registro, e o registro não pede "Conferir o laudo", mesmo com "pode conferir" do back', async ({ page }) => {
  await reiniciar()
  const lumeral = IDS_DO_ESTADO_BASE.documentoDaLumeral
  // O back da dev calcula "pode conferir" sem olhar a situação: manda verdadeiro também no laudo já conferido.
  await trocarItensDaLinha(page, (item) => {
    item['podeConferir'] = true
  })
  await page.route(new RegExp(`/api/v1/documents/${lumeral}$`), async (rota) => {
    const resposta = await rota.fetch()
    await rota.fulfill({ response: resposta, json: { ...((await resposta.json()) as object), podeConferir: true } })
  })
  await abrirComo(page, 'medica')
  const item = page.locator(`#reg-${lumeral}`)
  await expect(item.locator('h3 a')).toHaveAttribute('href', `/c/${filho}/registro/${lumeral}`)
  await expect(item.getByRole('link', { name: /^Conferir/ })).toHaveCount(0)
  await item.locator('h3 a').click()
  await expect(page.getByRole('heading', { level: 2, name: /Lumeral/ })).toBeVisible()
  await expect(page.getByRole('link', { name: /^Conferir/ })).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Ver os exames' })).toBeVisible()
})

test('a folha, a miniatura e o ponto do fio respondem juntos ao mouse, ao teclado e ao clique', async ({ page }, info) => {
  test.skip(noTelefone(info), 'Mouse e teclado: no computador')
  await reiniciar()
  await abrirComo(page, 'medica')
  const item = page.locator(`#reg-${IDS_DO_ESTADO_BASE.documentoDaLumeral}`)
  const folha = item.locator('article')
  const titulo = item.locator('h3 a')
  const miniatura = item.locator('img')
  // O ponto do fio é o primeiro filho do item (ui/fio/Fio.tsx, FioItem).
  const ponto = item.locator('xpath=./span[1]')
  await expect(folha).toBeVisible()
  await expect.poll(() => estilo(folha, 'border-top-color')).toBe(COR.linhaCampo)
  await expect.poll(() => estilo(ponto, 'background-color')).toBe(COR.escuro)
  expect(await estilo(titulo, 'text-decoration-line')).toBe('none')

  // O mouse na miniatura: a folha, o título e o ponto respondem junto com ela. Nada cresce.
  const tamanhoDaFolha = await folha.boundingBox()
  await miniatura.hover()
  await expect.poll(() => estilo(folha, 'border-top-color')).toBe(COR.tinta2)
  await expect.poll(() => estilo(titulo, 'text-decoration-line')).toBe('underline')
  await expect.poll(() => estilo(ponto, 'background-color')).toBe(COR.forte)
  await expect.poll(() => estilo(miniatura, 'border-top-color')).toBe(COR.tinta2)
  expect(await folha.boundingBox()).toEqual(tamanhoDaFolha)
  // O mouse na folha: o mesmo, e a miniatura responde junto.
  await page.mouse.move(1, 1)
  await expect.poll(() => estilo(ponto, 'background-color')).toBe(COR.escuro)
  await folha.hover({ position: { x: 40, y: 10 } })
  await expect.poll(() => estilo(folha, 'border-top-color')).toBe(COR.tinta2)
  await expect.poll(() => estilo(miniatura, 'border-top-color')).toBe(COR.tinta2)
  await page.mouse.move(1, 1)
  await expect.poll(() => estilo(folha, 'border-top-color')).toBe(COR.linhaCampo)

  // Pelo teclado (o foco chega pela tecla): o mesmo, mais o contorno de 2 px na folha.
  await titulo.focus()
  await page.keyboard.press('Shift+Tab')
  await page.keyboard.press('Tab')
  await expect(titulo).toBeFocused()
  await expect.poll(() => estilo(folha, 'outline-style')).toBe('solid')
  expect(await estilo(folha, 'outline-width')).toBe('2px')
  await expect.poll(() => estilo(ponto, 'background-color')).toBe(COR.forte)
  await expect.poll(() => estilo(folha, 'border-top-color')).toBe(COR.tinta2)
  await titulo.blur()

  // Apertado: o fundo da folha vai a --campo enquanto o botão está embaixo. Soltar longe dela não abre nada.
  const caixa = await folha.boundingBox()
  if (!caixa) throw new Error('A folha do registro não apareceu')
  await page.mouse.move(caixa.x + 40, caixa.y + 10)
  await page.mouse.down()
  await expect.poll(() => estilo(folha, 'background-color')).toBe(COR.campo)
  await page.mouse.move(1, 1)
  await page.mouse.up()
  await expect.poll(() => estilo(folha, 'background-color')).toBe(COR.branco)
  await expect(page).toHaveURL(new RegExp(`${casa}(\\?parado=1)?$`))
})

test('os exames da coluna são linhas que abrem: a folha branca aparece atrás do nome', async ({ page }, info) => {
  test.skip(noTelefone(info), 'Mouse: no computador')
  await reiniciar()
  await abrirComo(page, 'medica')
  const coluna = page.getByRole('region', { name: 'Exames' })
  const nome = { name: 'Hemoglobina glicada (HbA1c)', exact: true }
  const link = coluna.getByRole('link', nome)
  // O "has" procura dentro de cada item: o localizador dele começa no item, não na coluna.
  const linha = coluna.getByRole('listitem').filter({ has: page.getByRole('link', nome) })
  await expect(linha).toBeVisible()
  await expect.poll(() => estilo(linha, 'background-color', '::before')).toBe('rgba(0, 0, 0, 0)')
  await link.hover()
  await expect.poll(() => estilo(linha, 'background-color', '::before')).toBe(COR.branco)
  await expect.poll(() => estilo(link, 'text-decoration-line')).toBe('underline')
  // "Ver os N exames" é link de texto: no mouse, o sublinhado engrossa; a cor não muda.
  const todos = coluna.getByRole('link', { name: /^Ver os \d+ exames$/ })
  if ((await todos.count()) > 0) {
    const cor = await estilo(todos, 'color')
    await todos.hover()
    await expect.poll(() => estilo(todos, 'text-decoration-thickness')).toBe('2px')
    expect(await estilo(todos, 'color')).toBe(cor)
  }
})
