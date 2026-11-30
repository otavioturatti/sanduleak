// O arranjo de cada tela nos tamanhos da revisão de 29/11/2026 (web/src/LEIA.md, "Altura e rolagem"). Mede pelo DOM,
// não por imagem: rolagem de lado, o vazio depois do último conteúdo, o campo e o botão principal das tarefas à vista
// sem rolar, nenhuma área que rola por dentro nas seções, nada escondido atrás da doca do telefone e o quadro de
// 1440 px centrado a 1920, com o corpo terminando na mesma borda direita do topo.
// Computador: 1920 x 900, 1536 x 730, 1440 x 900 e 1366 x 650 (a entrada também em 1280 x 620). Telefone: 390 x 844 e
// 360 x 640. Cada tela roda no projeto do seu arranjo (o telefone tem toque).
import type { Locator, Page } from '@playwright/test'
import { criarLaudo, reiniciar } from './apoio/duplo.ts'
import { CRIANCA, IDS_DO_ESTADO_BASE, entrarComo, pedirLinkDeEntrada } from './apoio/entrar.ts'
import { expect, test } from './apoio/teste.ts'

const backReal = process.env.E2E_BACK_REAL === '1'

test.beforeEach(() => {
  test.skip(backReal, 'Usa as contas, os laudos montados (criarLaudo) e as rotas de controle do servidor falso')
})

interface Tamanho {
  nome: string
  largura: number
  altura: number
}

const COMPUTADOR: Tamanho[] = [
  { nome: '1920x900', largura: 1920, altura: 900 },
  { nome: '1536x730', largura: 1536, altura: 730 },
  { nome: '1440x900', largura: 1440, altura: 900 },
  { nome: '1366x650', largura: 1366, altura: 650 },
]
const NOTEBOOK_BAIXO: Tamanho = { nome: '1280x620', largura: 1280, altura: 620 }
const TELEFONE: Tamanho[] = [
  { nome: '390x844', largura: 390, altura: 844 },
  { nome: '360x640', largura: 360, altura: 640 },
]

const FILHO = CRIANCA.childId
const CASA = `/c/${FILHO}`
/** O quadro de tudo o que não é fundo (estilo/tokens.css, --quadro). */
const QUADRO = 1440
/** Respiro máximo entre o último conteúdo e o fim da página, quando ela rola. */
const RESPIRO_MAXIMO = 48

/**
 * tarefa: o campo e o botão principal aparecem sem rolar. janela: no computador, a página tem a altura exata da
 * janela (o papel e a coluna rolam cada um por dentro). secao: a página rola sozinha, sem área que role por dentro.
 * ceu: tela de céu inteiro (a lista de muitas crianças pode rolar por dentro, com o alto preso).
 */
type Tipo = 'tarefa' | 'janela' | 'secao' | 'ceu'

interface Tela {
  nome: string
  tipo: Tipo
  /** Abre a tela no estado medido. */
  abrir: (page: Page, telefone: boolean) => Promise<void>
  campo?: (page: Page, telefone: boolean) => Locator
  botao?: (page: Page, telefone: boolean) => Locator
  /** A página não pode rolar nada nestes tamanhos do computador (a entrada, pedido do Arthur). */
  semRolar?: boolean
  /** A tela fica só num arranjo. */
  so?: 'computador' | 'telefone'
  /** Casa da criança: o corpo termina na mesma borda direita da conta do topo (a 1920). */
  mesmaBorda?: boolean
}

async function esperarAsLetras(page: Page): Promise<void> {
  await page.evaluate(() => document.fonts.ready.then(() => undefined))
  await page.waitForTimeout(250)
}

async function abrirComo(page: Page, pessoa: Parameters<typeof entrarComo>[1], destino: string, pronto: Locator): Promise<void> {
  await reiniciar()
  await entrarComo(page, pessoa, `${destino}${destino.includes('?') ? '&' : '?'}parado=1`)
  await expect(pronto.first()).toBeVisible({ timeout: 15_000 })
}

async function abrirOLaudo(page: Page, cenario: string, pessoa: 'medica' | 'familia', pronto: (page: Page) => Locator): Promise<void> {
  await reiniciar()
  const laudo = await criarLaudo({ cenario, pessoa, ate: 'lido' })
  await entrarComo(page, pessoa, `/c/${laudo.childId}/laudo/${laudo.documentId}?parado=1`)
  await expect(pronto(page).first()).toBeVisible({ timeout: 15_000 })
}

const TELAS: Tela[] = [
  {
    nome: 'entrar',
    tipo: 'tarefa',
    semRolar: true,
    abrir: async (page) => {
      await reiniciar()
      await page.goto('/entrar?parado=1')
      await expect(page.getByRole('heading', { name: 'Entrar no Sanduleak' })).toBeVisible()
    },
    campo: (page) => page.getByLabel('E-mail'),
    botao: (page) => page.getByRole('button', { name: 'Pedir o link' }),
  },
  {
    nome: 'entrar, link pedido',
    tipo: 'tarefa',
    semRolar: true,
    abrir: async (page) => {
      await reiniciar()
      await page.goto('/entrar?parado=1')
      await page.getByLabel('E-mail').fill('iolanda@quintal.example')
      await page.getByLabel('Celular, com DDD').fill('(00) 90000-0001')
      await page.getByRole('button', { name: 'Pedir o link' }).click()
      await expect(page.getByRole('heading', { name: 'Abra o link no seu e-mail' })).toBeVisible()
    },
  },
  {
    nome: 'entrar, abrir o link',
    tipo: 'tarefa',
    semRolar: true,
    abrir: async (page) => {
      await reiniciar()
      const { link } = await pedirLinkDeEntrada('medica')
      await page.goto(link.replace(/^https?:\/\/[^/]+/, '').replace('/entrar#', '/entrar?parado=1#'))
      await expect(page.getByRole('button', { name: 'Entrar', exact: true })).toBeVisible()
    },
    botao: (page) => page.getByRole('button', { name: 'Entrar', exact: true }),
  },
  {
    nome: 'entrar, código do SMS',
    tipo: 'tarefa',
    semRolar: true,
    abrir: async (page) => {
      await reiniciar()
      const { link } = await pedirLinkDeEntrada('medica')
      await page.goto(link.replace(/^https?:\/\/[^/]+/, '').replace('/entrar#', '/entrar?parado=1#'))
      await page.getByRole('button', { name: 'Entrar', exact: true }).click()
      await expect(page.getByRole('heading', { name: 'Digite o código do SMS' })).toBeVisible()
      await page.getByRole('heading', { name: 'Digite o código do SMS' }).blur()
    },
    campo: (page) => page.getByLabel('Código', { exact: true }),
    botao: (page) => page.getByRole('button', { name: 'Entrar', exact: true }),
  },
  {
    nome: 'crianças',
    tipo: 'ceu',
    abrir: (page) => abrirComo(page, 'medica', '/criancas', page.getByRole('heading', { name: 'Escolha a criança' })),
  },
  {
    nome: 'criar o histórico',
    tipo: 'tarefa',
    abrir: (page) => abrirComo(page, 'nova', '/criar', page.getByLabel('Nome completo')),
    campo: (page) => page.getByLabel('Nome completo'),
    botao: (page, telefone) => page.getByRole('button', { name: telefone ? /Enviar para conferir/ : 'Enviar para o time conferir' }),
  },
  {
    nome: 'sair',
    tipo: 'tarefa',
    abrir: (page) => abrirComo(page, 'medica', '/sair', page.getByRole('button', { name: 'Sair', exact: true })),
    botao: (page) => page.getByRole('button', { name: 'Sair', exact: true }),
  },
  {
    nome: 'linha do tempo da médica',
    tipo: 'secao',
    mesmaBorda: true,
    abrir: (page) => abrirComo(page, 'medica', CASA, page.getByRole('heading', { name: 'Linha do tempo' })),
  },
  {
    nome: 'linha do tempo da família',
    tipo: 'secao',
    mesmaBorda: true,
    abrir: (page) => abrirComo(page, 'familia', CASA, page.getByRole('heading', { name: 'Sobre a criança' })),
  },
  {
    nome: 'registro aberto',
    tipo: 'janela',
    mesmaBorda: true,
    abrir: (page) =>
      abrirComo(page, 'medica', `${CASA}/registro/${IDS_DO_ESTADO_BASE.documentoAntigoDeAbril}`, page.getByRole('img', { name: /página 1/ })),
  },
  {
    nome: 'escrever o cartão',
    tipo: 'tarefa',
    mesmaBorda: true,
    abrir: (page) => abrirComo(page, 'familia', `${CASA}/sobre`, page.getByRole('textbox')),
    campo: (page) => page.getByRole('textbox').first(),
    botao: (page) => page.getByRole('button', { name: 'Guardar', exact: true }),
  },
  {
    nome: 'enviar',
    tipo: 'tarefa',
    abrir: (page, telefone) => abrirComo(page, telefone ? 'familia' : 'medica', `${CASA}/enviar`, page.getByRole('button', { name: 'Escolher PDF' })),
    botao: (page) => page.getByRole('button', { name: 'Escolher PDF' }),
  },
  {
    nome: 'conferência',
    tipo: 'janela',
    mesmaBorda: true,
    abrir: (page, telefone) =>
      abrirOLaudo(page, 'cena', telefone ? 'familia' : 'medica', (p) => p.getByRole('heading', { name: '2 valores para conferir' })),
    campo: (page) => page.getByRole('textbox', { name: /^Valor que está no laudo/ }).first(),
    botao: (page) => page.getByRole('button', { name: /^Confirmar laudo/ }),
  },
  {
    nome: 'laudo da família para a médica',
    tipo: 'janela',
    so: 'computador',
    abrir: (page) =>
      abrirComo(page, 'medica', `${CASA}/laudo/${IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro}`, page.getByRole('button', { name: 'Conferir também' })),
    botao: (page) => page.getByRole('button', { name: 'Conferir também' }),
  },
  {
    nome: 'registro à mão',
    tipo: 'janela',
    abrir: (page, telefone) =>
      abrirOLaudo(page, 'sem-leitura', telefone ? 'familia' : 'medica', (p) => p.getByRole('heading', { name: 'O leitor não conseguiu ler' })),
    campo: (page) => page.getByLabel('Tipo do documento'),
    botao: (page) => page.getByRole('button', { name: 'Registrar tipo e data' }),
  },
  {
    nome: 'exames',
    tipo: 'secao',
    mesmaBorda: true,
    abrir: (page, telefone) =>
      abrirComo(page, telefone ? 'familia' : 'medica', `${CASA}/exames`, page.getByRole('link', { name: 'Colesterol total', exact: true })),
  },
  {
    nome: 'gráfico de um exame',
    tipo: 'secao',
    mesmaBorda: true,
    abrir: async (page, telefone) => {
      await abrirComo(page, telefone ? 'familia' : 'medica', `${CASA}/exames`, page.getByRole('link', { name: 'Colesterol total', exact: true }))
      await page.getByRole('link', { name: 'Colesterol total', exact: true }).first().click()
      await expect(page.getByRole('heading', { level: 2, name: 'Colesterol total' })).toBeVisible()
    },
  },
  {
    nome: 'escola',
    tipo: 'secao',
    mesmaBorda: true,
    abrir: (page) => abrirComo(page, 'escola', `${CASA}/escola`, page.getByRole('link', { name: 'Nova observação' })),
  },
  {
    nome: 'nova observação da escola',
    tipo: 'tarefa',
    abrir: (page) => abrirComo(page, 'escola', `${CASA}/escola/observacao`, page.getByLabel('Tema')),
    campo: (page) => page.getByLabel('Tema'),
    botao: (page) => page.getByRole('button', { name: 'Guardar observação' }),
  },
  {
    nome: 'não encontramos',
    tipo: 'ceu',
    abrir: (page) => abrirComo(page, 'medica', '/um-endereco-que-nao-existe', page.getByRole('link', { name: /crianças/i })),
  },
]

interface Medida {
  larguraDaPagina: number
  alturaDaPagina: number
  /** O fim do último conteúdo, em y da página (o que passa de quem recorta conta só até a borda de quem recorta). */
  fimDoConteudo: number
  /** O alto da doca do telefone, em y da janela (nula sem doca). */
  docaNoAlto: number | null
  /** As partes (fora da página) que rolam por dentro agora. */
  rolamPorDentro: string[]
  /** Conteúdo que fica atrás da doca, com a página rolada até onde ela vai. */
  atrasDaDoca: string[]
  /** Os quadros (o conteúdo do topo, o corpo, o céu inteiro): borda esquerda e largura. */
  quadros: { esquerda: number; largura: number }[]
  /** A borda direita do conteúdo do corpo e a da conta do topo, em x da janela. */
  bordaDoCorpo: number | null
  bordaDoTopo: number | null
}

/** Mede a tela inteira no navegador. Rola até o fim para ver a doca e volta ao alto. */
async function medir(page: Page): Promise<Medida> {
  return page.evaluate(async () => {
    const fixos = new Map<Element, boolean>()
    const ehFixo = (el: Element | null): boolean => {
      if (!el || el === document.body) return false
      const guardado = fixos.get(el)
      if (guardado !== undefined) return guardado
      const estilo = getComputedStyle(el)
      const fixo = estilo.position === 'fixed' || el.tagName === 'DIALOG' || ehFixo(el.parentElement)
      fixos.set(el, fixo)
      return fixo
    }
    const visivel = (el: Element): boolean => {
      const r = el.getBoundingClientRect()
      if (r.width < 1 || r.height < 1) return false
      const estilo = getComputedStyle(el)
      return estilo.visibility !== 'hidden' && estilo.display !== 'none' && Number(estilo.opacity) > 0.05
    }
    const temTextoProprio = (el: Element): boolean =>
      Array.from(el.childNodes).some((n) => n.nodeType === Node.TEXT_NODE && (n.textContent ?? '').trim() !== '')
    const ehConteudo = (el: Element): boolean => {
      if (el.closest('svg[data-fio-entrada]')) return false
      // O item de lista conta inteiro: o alvo de toque de 44 px é conteúdo, não só a linha do texto dentro dele.
      if (['IMG', 'INPUT', 'TEXTAREA', 'BUTTON', 'SELECT', 'LI'].includes(el.tagName)) return true
      if (el.tagName === 'svg') return true
      if (temTextoProprio(el)) return true
      const estilo = getComputedStyle(el)
      const borda = parseFloat(estilo.borderBottomWidth) > 0 && estilo.borderBottomColor !== 'rgba(0, 0, 0, 0)' && estilo.borderBottomStyle !== 'none'
      return borda && !el.closest('svg')
    }
    /** O retângulo do elemento recortado por quem recorta em volta (coluna que rola, papel, lista com overflow clip). */
    const recortado = (el: Element): DOMRect | null => {
      let r = el.getBoundingClientRect()
      let topo = r.top
      let fim = r.bottom
      for (let pai = el.parentElement; pai && pai !== document.body && pai !== document.documentElement; pai = pai.parentElement) {
        const estilo = getComputedStyle(pai)
        if (estilo.overflowY !== 'visible') {
          const rp = pai.getBoundingClientRect()
          topo = Math.max(topo, rp.top)
          fim = Math.min(fim, rp.bottom)
        }
      }
      if (fim - topo < 1) return null
      r = new DOMRect(r.left, topo, r.width, fim - topo)
      return r
    }
    const descrever = (el: Element) => `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ''}.${String(el.className).split(' ')[0] ?? ''} "${(el.textContent ?? '').trim().slice(0, 40)}"`

    const conteudos = () =>
      Array.from(document.body.querySelectorAll('*')).filter((el) => !ehFixo(el) && ehConteudo(el) && visivel(el))

    // O fim do conteúdo, com a página no alto
    window.scrollTo(0, 0)
    await new Promise((pronto) => requestAnimationFrame(() => requestAnimationFrame(pronto)))
    let fimDoConteudo = 0
    for (const el of conteudos()) {
      const r = recortado(el)
      if (r) fimDoConteudo = Math.max(fimDoConteudo, r.bottom + window.scrollY)
    }

    const rolamPorDentro: string[] = []
    for (const el of Array.from(document.body.querySelectorAll('*'))) {
      const estilo = getComputedStyle(el)
      if (!['auto', 'scroll'].includes(estilo.overflowY) || el.tagName === 'TEXTAREA' || el.tagName === 'DIALOG') continue
      if (!visivel(el) || el.scrollHeight <= el.clientHeight + 1) continue
      rolamPorDentro.push(descrever(el))
    }

    const quadros = Array.from(document.querySelectorAll('[data-quadro], main#conteudo'))
      .filter(visivel)
      .map((el) => {
        const r = el.getBoundingClientRect()
        return { esquerda: Math.round(r.left), largura: Math.round(r.width) }
      })

    // A borda direita: o conteúdo do corpo (main) e a conta do topo (o que fica na metade direita do header)
    const main = document.querySelector('main#conteudo')
    const topo = document.querySelector('header[data-topo]')
    let bordaDoCorpo: number | null = null
    let bordaDoTopo: number | null = null
    if (main && topo) {
      for (const el of Array.from(main.querySelectorAll('*'))) {
        if (!ehConteudo(el) || !visivel(el) || el.tagName === 'svg' || el.closest('svg')) continue
        bordaDoCorpo = Math.max(bordaDoCorpo ?? 0, el.getBoundingClientRect().right)
      }
      for (const el of Array.from(topo.querySelectorAll('*'))) {
        if (!temTextoProprio(el) || !visivel(el)) continue
        const r = el.getBoundingClientRect()
        if (r.left > window.innerWidth / 2) bordaDoTopo = Math.max(bordaDoTopo ?? 0, r.right)
      }
    }

    // A doca e o que fica atrás dela, com a página rolada até o fim
    window.scrollTo(0, document.documentElement.scrollHeight)
    await new Promise((pronto) => setTimeout(pronto, 350))
    const doca = Array.from(document.body.querySelectorAll('*')).find((el) => {
      if (getComputedStyle(el).position !== 'fixed' || el.tagName === 'DIALOG') return false
      const r = el.getBoundingClientRect()
      return r.height > 40 && r.bottom >= window.innerHeight - 1 && r.top > window.innerHeight / 2
    })
    const docaNoAlto = doca ? doca.getBoundingClientRect().top : null
    const atrasDaDoca: string[] = []
    if (doca && docaNoAlto !== null) {
      for (const el of conteudos()) {
        const r = recortado(el)
        if (r && r.bottom > docaNoAlto + 1 && r.top < window.innerHeight) atrasDaDoca.push(descrever(el))
      }
    }
    const medida = {
      larguraDaPagina: document.documentElement.scrollWidth,
      alturaDaPagina: document.documentElement.scrollHeight,
      fimDoConteudo: Math.round(fimDoConteudo),
      docaNoAlto,
      rolamPorDentro,
      atrasDaDoca,
      quadros,
      bordaDoCorpo: bordaDoCorpo === null ? null : Math.round(bordaDoCorpo),
      bordaDoTopo: bordaDoTopo === null ? null : Math.round(bordaDoTopo),
    }
    window.scrollTo(0, 0)
    return medida
  })
}

/** O elemento inteiro à vista, sem rolar, e acima da doca quando ele não está nela. */
async function inteiroAVista(page: Page, alvo: Locator, rotulo: string, docaNoAlto: number | null): Promise<void> {
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.waitForTimeout(150)
  const caixa = await alvo.boundingBox()
  expect(caixa, `${rotulo}: não apareceu`).not.toBeNull()
  if (!caixa) return
  const janela = page.viewportSize()
  expect(janela).not.toBeNull()
  if (!janela) return
  const naDoca = await alvo.evaluate((el) => {
    for (let p: Element | null = el; p; p = p.parentElement) if (getComputedStyle(p).position === 'fixed') return true
    return false
  })
  const fim = naDoca || docaNoAlto === null ? janela.height : docaNoAlto
  expect(caixa.y, `${rotulo}: começa acima da janela`).toBeGreaterThanOrEqual(-1)
  expect(caixa.y + caixa.height, `${rotulo}: passa do pé da janela${naDoca || docaNoAlto === null ? '' : ' (ou fica atrás da doca)'}`).toBeLessThanOrEqual(fim + 1)
}

async function conferirATela(page: Page, tela: Tela, tamanho: Tamanho, telefone: boolean): Promise<void> {
  await page.setViewportSize({ width: tamanho.largura, height: tamanho.altura })
  await tela.abrir(page, telefone)
  await esperarAsLetras(page)
  const m = await medir(page)
  const onde = `${tela.nome} em ${tamanho.nome}`

  expect(m.larguraDaPagina, `${onde}: a página rola de lado`).toBeLessThanOrEqual(tamanho.largura)

  if (m.alturaDaPagina > tamanho.altura + 1) {
    const reserva = m.docaNoAlto === null ? RESPIRO_MAXIMO : tamanho.altura - m.docaNoAlto + 16 + 8
    expect(m.alturaDaPagina - m.fimDoConteudo, `${onde}: vazio depois do último conteúdo (página de ${m.alturaDaPagina}, conteúdo até ${m.fimDoConteudo})`).toBeLessThanOrEqual(reserva)
  }

  // O conteúdo cabe na janela: a página não rola nem uns pixels por causa do respiro do pé (no telefone, o pé é a doca).
  if (!telefone && m.fimDoConteudo <= tamanho.altura) {
    expect(m.alturaDaPagina, `${onde}: o conteúdo acaba em ${m.fimDoConteudo} e mesmo assim a página rola`).toBeLessThanOrEqual(tamanho.altura)
  }

  if (!telefone && (tela.semRolar || tela.tipo === 'janela')) {
    expect(m.alturaDaPagina, `${onde}: a página rola`).toBeLessThanOrEqual(tamanho.altura)
  }

  if (tela.tipo === 'secao') expect(m.rolamPorDentro, `${onde}: área que rola por dentro numa seção`).toEqual([])
  if (tela.tipo === 'tarefa' && !telefone) expect(m.rolamPorDentro, `${onde}: área que rola por dentro numa tarefa`).toEqual([])
  if (tela.tipo === 'ceu') expect(m.rolamPorDentro.length + (m.alturaDaPagina > tamanho.altura + 1 ? 1 : 0), `${onde}: mais de uma barra de rolagem`).toBeLessThanOrEqual(1)

  if (telefone) expect(m.atrasDaDoca, `${onde}: conteúdo atrás da doca com a página rolada até o fim`).toEqual([])

  if (tela.campo) await inteiroAVista(page, tela.campo(page, telefone).first(), `${onde}, o campo`, m.docaNoAlto)
  if (tela.botao) await inteiroAVista(page, tela.botao(page, telefone).first(), `${onde}, o botão principal`, m.docaNoAlto)

  if (tamanho.largura === 1920) {
    const margem = (tamanho.largura - QUADRO) / 2
    expect(m.quadros.length, `${onde}: sem quadro`).toBeGreaterThan(0)
    for (const quadro of m.quadros) {
      expect(quadro, `${onde}: o quadro não está centrado`).toEqual({ esquerda: margem, largura: QUADRO })
    }
    if (tela.mesmaBorda && m.bordaDoCorpo !== null && m.bordaDoTopo !== null) {
      expect(Math.abs(m.bordaDoCorpo - m.bordaDoTopo), `${onde}: o corpo termina em ${m.bordaDoCorpo} e a conta do topo em ${m.bordaDoTopo}`).toBeLessThanOrEqual(16)
    }
  }
}

for (const tela of TELAS) {
  test.describe(tela.nome, () => {
    for (const tamanho of [...COMPUTADOR, ...(tela.semRolar ? [NOTEBOOK_BAIXO] : [])]) {
      test(`computador ${tamanho.nome}`, async ({ page }) => {
        test.skip(test.info().project.name !== 'computador' || tela.so === 'telefone', 'tamanho de computador')
        await conferirATela(page, tela, tamanho, false)
      })
    }
    for (const tamanho of TELEFONE) {
      test(`telefone ${tamanho.nome}`, async ({ page }) => {
        test.skip(test.info().project.name !== 'telefone' || tela.so === 'computador', 'tamanho de telefone')
        await conferirATela(page, tela, tamanho, true)
      })
    }
  })
}
