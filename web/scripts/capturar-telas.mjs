// Captura todas as telas e estados principais do aplicativo, com a página inteira (o vazio no fim da rolagem também
// aparece), em seis tamanhos: o monitor grande (1920 x 900), o monitor mais provável do Arthur (1536 x 730), o
// computador das maquetes (1440 x 900), um notebook pequeno (1366 x 650), o telefone (390 x 844) e o telefone pequeno
// (360 x 640). Serve para revisar a cara do aplicativo sem subi-lo: quem revisa olha os arquivos e o indice.txt
// (arquivo, rota, conta, estado).
//
// Só não é da página inteira a captura em que o assunto fica preso à janela: a linha do tempo rolada até o fim (o
// topo encolhido no alto) e as folhas presas ao pé do telefone (a conta, o valor do ponto, baixar o laudo).
//
// Uso, de dentro de web/, com o servidor falso e o Vite de pé (npm run duplo e npm run dev):
//   node scripts/capturar-telas.mjs [pasta de saída]
// As portas vêm de PORTA_FRONT e PORTA_DUPLO (como no resto do projeto). Sem pasta, a saída é capturas/revisao.
// Para conferir um caso: SO_ESTES=entrar-codigo,laudo-lendo (fluxo-estado), SO_TAMANHOS=1366x650, TAMANHOS (abaixo) e
// MEDIR=1 (escreve a altura da página e onde a folha da vez acaba).
// Só um navegador, uma tela por vez. O estado do servidor falso é reiniciado antes de cada tela que muda dado.
// Só dado fictício: as contas e os laudos são os do servidor falso.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'
import { pdfDeExemplo } from '../src/telas/enviar/pdfDeExemplo.ts'

const WEB = fileURLToPath(new URL('..', import.meta.url))
const PORTA_FRONT = process.env.PORTA_FRONT ?? '5173'
const PORTA_DUPLO = process.env.PORTA_DUPLO ?? '8180'
const BASE = process.env.BASE ?? `http://localhost:${PORTA_FRONT}`
const DUPLO = process.env.DUPLO_URL ?? `http://127.0.0.1:${PORTA_DUPLO}`
const SAIDA = path.resolve(process.argv[2] ?? path.join(WEB, 'capturas', 'revisao'))
const SO = process.env.SO_ESTES ? new Set(process.env.SO_ESTES.split(',')) : null

// Outros tamanhos, para conferir um caso: TAMANHOS=1280x620,360x640t (o "t" final é telefone).
const TAMANHOS = (
  process.env.TAMANHOS
    ? process.env.TAMANHOS.split(',').map((t) => {
        const [largura, altura] = t.replace(/t$/, '').split('x').map(Number)
        return { nome: t.replace(/t$/, ''), largura, altura, telefone: t.endsWith('t') }
      })
    : [
        { nome: '1920x900', largura: 1920, altura: 900, telefone: false },
        { nome: '1536x730', largura: 1536, altura: 730, telefone: false },
        { nome: '1440x900', largura: 1440, altura: 900, telefone: false },
        { nome: '1366x650', largura: 1366, altura: 650, telefone: false },
        { nome: '390x844', largura: 390, altura: 844, telefone: true },
        { nome: '360x640', largura: 360, altura: 640, telefone: true },
      ]
).filter((t) => !process.env.SO_TAMANHOS || process.env.SO_TAMANHOS.split(',').includes(t.nome))

const BENICIO = '01926a00-0000-7000-8000-0000000000c1'
const CASSIANA = '01926a00-0000-7000-8000-0000000000c3'
const CASA = `/c/${BENICIO}`
const DOC = {
  abril: '01926a00-0000-7000-8000-0000000000d1',
  outubro: '01926a00-0000-7000-8000-0000000000d2',
  fono: '01926a00-0000-7000-8000-0000000000d4',
}
const EMAIL = { medica: 'medica@exemplo.test' }

// ---------------------------------------------------------------------------------------------
// O servidor falso
// ---------------------------------------------------------------------------------------------

async function controlar(caminho, corpo) {
  const resposta = await fetch(`${DUPLO}/__duplo/${caminho}`, {
    method: corpo === undefined ? 'GET' : 'POST',
    headers: corpo === undefined ? {} : { 'Content-Type': 'application/json' },
    body: corpo === undefined ? undefined : JSON.stringify(corpo),
  })
  if (!resposta.ok) throw new Error(`O servidor falso respondeu ${resposta.status} em ${caminho}`)
  return resposta
}
const reiniciar = (opcoes = {}) => controlar('reiniciar', opcoes)
const avancarRelogio = (ms) => controlar('relogio', { avancarMs: ms })
const proximoEnvio = (cenario) => controlar('proximo-envio', { cenario })

async function criarLaudo(pedido) {
  const resposta = await fetch(`${DUPLO}/__duplo/laudo`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(pedido) })
  if (resposta.status !== 201) throw new Error(`O servidor falso não criou o laudo (${resposta.status})`)
  return resposta.json()
}

/** Pede o link de entrada da médica pela porta do back e lê na caixa de saída. */
async function linkDeEntrada() {
  const desde = Date.now() - 1000
  const pessoas = (await (await controlar('pessoas')).json()).items
  const medica = pessoas.find((p) => p.chave === 'medica')
  const resposta = await fetch(`${DUPLO}/api/v1/auth/link`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Origin: `http://localhost:${PORTA_FRONT}` },
    body: JSON.stringify({ email: medica.email, celular: medica.celular }),
  })
  if (resposta.status !== 202) throw new Error(`Pedir o link deu ${resposta.status}`)
  for (let i = 0; i < 50; i++) {
    const caixa = (await (await controlar('caixa')).json()).items
    const aviso = caixa.find((a) => a.para.toLowerCase() === EMAIL.medica && new Date(a.criadoEm).getTime() >= desde)
    const link = aviso ? /(https?:\/\/\S+#t=[A-Za-z0-9_-]+)/.exec(aviso.texto)?.[1] : undefined
    if (link) return link.replace('/entrar#', '/entrar?parado=1#')
    await new Promise((pronto) => setTimeout(pronto, 200))
  }
  throw new Error('O link de entrada não chegou na caixa de saída')
}

function pdfDaCena() {
  const paginas = ['laudo01-p1.png', 'laudo01-p2.png'].map((nome) => readFileSync(path.join(WEB, 'duplo', 'acervo', nome)))
  return { name: 'laudo-quelvara-2024-03.pdf', mimeType: 'application/pdf', buffer: Buffer.from(pdfDeExemplo(paginas, 'Laudo Quelvara laudo01, documento ficticio')) }
}

/** Arquivos de prova fictícios para criar o histórico, com a assinatura que o back confere. */
function prova(nome, tipo, bytes) {
  const cabeca = tipo === 'pdf' ? Buffer.from('%PDF-1.4\n% Documento ficticio, gerado para teste de software\n') : Buffer.from([0xff, 0xd8, 0xff, 0xe0])
  const buffer = Buffer.alloc(Math.max(bytes, cabeca.length), 0x20)
  cabeca.copy(buffer)
  return { name: nome, mimeType: tipo === 'pdf' ? 'application/pdf' : 'image/jpeg', buffer }
}

// ---------------------------------------------------------------------------------------------
// Apoio das telas
// ---------------------------------------------------------------------------------------------

const parado = (caminho) => `${caminho}${caminho.includes('?') ? '&' : '?'}parado=1`

async function entrarComo(pagina, pessoa, destino) {
  await pagina.goto(`${BASE}/__duplo/entrar?pessoa=${pessoa}&destino=${encodeURIComponent(parado(destino))}`)
}

async function ver(localizador, tempo = 15_000) {
  await localizador.first().waitFor({ state: 'visible', timeout: tempo })
}

async function papelPronto(pagina) {
  const papel = pagina.getByRole('img', { name: /^(Página \d|Laudo|.*página \d)/ }).first()
  try {
    await papel.waitFor({ state: 'visible', timeout: 8_000 })
    await papel.evaluate((imagem) => (imagem instanceof HTMLImageElement ? imagem.decode().catch(() => undefined) : undefined))
  } catch {
    // Tela sem papel (a página não abre para quem olha): segue.
  }
}

async function enviarACena(pagina, telefone) {
  await entrarComo(pagina, telefone ? 'familia' : 'medica', `${CASA}/enviar`)
  await pagina.locator('input[type=file]').setInputFiles(pdfDaCena())
  await ver(pagina.getByRole('heading', { name: 'Confira antes de enviar' }))
  await pagina.getByRole('button', { name: 'Enviar', exact: true }).click()
  await pagina.waitForURL(/\/laudo\//, { timeout: 20_000 })
}

async function abrirOLaudo(pagina, cenario, pessoa, ate = 'lido') {
  const laudo = await criarLaudo({ cenario, pessoa, ate })
  await entrarComo(pagina, pessoa, `/c/${laudo.childId}/laudo/${laudo.documentId}`)
  await papelPronto(pagina)
}

/** O campo do valor da vez. */
const campoDoValor = (pagina) => pagina.getByRole('textbox', { name: /^Valor que está no laudo/ }).first()

async function abrirOGrafico(pagina, telefone, nome = 'Colesterol total') {
  await entrarComo(pagina, telefone ? 'familia' : 'medica', `${CASA}/exames`)
  await pagina.getByRole('link', { name: nome, exact: true }).first().click()
  await ver(pagina.getByRole('heading', { level: 2, name: nome }))
  await pagina.waitForTimeout(400)
}

// ---------------------------------------------------------------------------------------------
// Os estados: fluxo, estado, conta e o que fazer até a tela ficar como deve ser capturada
// ---------------------------------------------------------------------------------------------

const ESTADOS = [
  // Entrar
  {
    fluxo: 'entrar', estado: 'pedir-o-link', conta: 'nenhuma',
    async fazer({ pagina }) {
      await reiniciar()
      await pagina.goto(BASE + parado('/entrar'))
      await ver(pagina.getByRole('heading', { name: 'Entrar no Sanduleak' }))
    },
  },
  {
    fluxo: 'entrar', estado: 'link-pedido', conta: 'nenhuma',
    async fazer({ pagina }) {
      await reiniciar()
      await pagina.goto(BASE + parado('/entrar'))
      await pagina.getByLabel('E-mail').fill('iolanda@quintal.example')
      await pagina.getByLabel('Celular, com DDD').fill('(00) 90000-0001')
      await pagina.getByRole('button', { name: 'Pedir o link' }).click()
      await ver(pagina.getByRole('heading', { name: 'Abra o link no seu e-mail' }))
      await pagina.getByRole('heading', { name: 'Abra o link no seu e-mail' }).blur()
    },
  },
  {
    fluxo: 'entrar', estado: 'abrir-o-link', conta: 'medica (navegador novo)',
    async fazer({ pagina }) {
      await reiniciar()
      await pagina.goto(await linkDeEntrada())
      await ver(pagina.getByRole('button', { name: 'Entrar', exact: true }))
    },
  },
  {
    fluxo: 'entrar', estado: 'codigo', conta: 'medica (navegador novo)',
    async fazer({ pagina }) {
      await reiniciar()
      await pagina.goto(await linkDeEntrada())
      await pagina.getByRole('button', { name: 'Entrar', exact: true }).click()
      await ver(pagina.getByRole('heading', { name: 'Digite o código do SMS' }))
      await pagina.getByRole('heading', { name: 'Digite o código do SMS' }).blur()
    },
  },

  // Crianças, criar, aguardando, sair, conta
  {
    fluxo: 'criancas', estado: 'medica-8', conta: 'medica',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', '/criancas')
      await ver(pagina.getByRole('heading', { name: 'Escolha a criança' }))
    },
  },
  {
    fluxo: 'criancas', estado: 'conta-nova', conta: 'nova',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'nova', '/criancas')
      await ver(pagina.getByRole('link', { name: 'Criar o histórico' }))
    },
  },
  {
    fluxo: 'criancas', estado: 'criar', conta: 'nova',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'nova', '/criar')
      await ver(pagina.getByLabel('Nome completo'))
      await pagina.getByLabel('Nome completo').fill('Aurora Belmonte Quintela')
      await pagina.getByLabel('Data de nascimento').pressSequentially('31082017')
      await pagina.locator('input[type=file]').nth(0).setInputFiles(prova('certidao-ficticia.pdf', 'pdf', 1_258_291))
      await pagina.getByLabel('Data de nascimento').blur()
    },
  },
  {
    fluxo: 'criancas', estado: 'aguardando', conta: 'nova',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await entrarComo(pagina, 'nova', '/criar')
      await ver(pagina.getByLabel('Nome completo'))
      await pagina.getByLabel('Nome completo').fill('Aurora Belmonte Quintela')
      await pagina.getByLabel('Data de nascimento').pressSequentially('31082017')
      await pagina.locator('input[type=file]').nth(0).setInputFiles(prova('certidao-ficticia.pdf', 'pdf', 1_258_291))
      await pagina.locator('input[type=file]').nth(1).setInputFiles(prova('documento-ficticio.jpg', 'jpg', 860_160))
      await pagina.getByRole('button', { name: telefone ? /Enviar para conferir/ : 'Enviar para o time conferir' }).click()
      await pagina.waitForURL(/\/aguardando\//, { timeout: 15_000 })
      await pagina.goto(BASE + parado(new URL(pagina.url()).pathname))
      await ver(pagina.getByRole('heading', { name: 'O time está conferindo o vínculo' }))
    },
  },
  {
    fluxo: 'sair', estado: 'pergunta', conta: 'medica',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', '/sair')
      await ver(pagina.getByRole('button', { name: 'Sair', exact: true }))
    },
  },
  {
    fluxo: 'conta', estado: 'folha-do-telefone', conta: 'medica', so: 'telefone',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', CASA)
      await pagina.getByRole('button', { name: 'Conta' }).click()
      await ver(pagina.getByRole('dialog'))
    },
    soAJanela: true,
  },

  // Linha do tempo
  {
    fluxo: 'linha', estado: 'medica', conta: 'medica',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', CASA)
      await ver(pagina.getByRole('heading', { name: 'Linha do tempo' }))
      await pagina.waitForTimeout(600)
    },
  },
  {
    fluxo: 'linha', estado: 'mae', conta: 'familia',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'familia', CASA)
      await ver(pagina.getByRole('heading', { name: 'Linha do tempo' }))
      await pagina.waitForTimeout(600)
    },
  },
  {
    fluxo: 'linha', estado: 'nivel-essencial', conta: 'profissional',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'profissional', CASA)
      await ver(pagina.getByRole('heading', { name: 'Linha do tempo' }))
      await pagina.waitForTimeout(600)
    },
  },
  {
    fluxo: 'linha', estado: 'vazia', conta: 'medica',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', `/c/${CASSIANA}`)
      await ver(pagina.getByRole('heading', { name: /começa aqui|ficam aqui/ }))
    },
  },
  {
    fluxo: 'linha', estado: 'filtro-saude', conta: 'familia',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'familia', CASA)
      await ver(pagina.getByRole('heading', { name: 'Linha do tempo' }))
      await pagina.getByRole('button', { name: /^Saúde/ }).first().click()
      await ver(pagina.getByRole('button', { name: 'Ver todos os registros' }))
      await pagina.mouse.move(1, 1)
    },
  },
  {
    fluxo: 'linha', estado: 'rolada-ate-o-fim', conta: 'medica',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', CASA)
      await ver(pagina.getByRole('heading', { name: 'Linha do tempo' }))
      await pagina.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
      await pagina.waitForTimeout(500)
    },
    // A janela como a pessoa vê no fim da rolagem: numa captura da página inteira, o topo encolhido (preso no alto)
    // apareceria no meio da imagem.
    soAJanela: true,
  },
  {
    fluxo: 'registro', estado: 'laudo', conta: 'medica',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', `${CASA}/registro/${DOC.abril}`)
      await papelPronto(pagina)
    },
  },
  {
    fluxo: 'registro', estado: 'a-mao', conta: 'familia',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'familia', `${CASA}/registro/${DOC.fono}`)
      await ver(pagina.getByRole('heading', { name: /fonoaudiologia/i }))
      await papelPronto(pagina)
    },
  },
  {
    fluxo: 'registro', estado: 'editar-o-cartao', conta: 'familia',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'familia', `${CASA}/sobre`)
      await ver(pagina.getByRole('textbox').first())
    },
  },

  // Enviar e o laudo
  {
    fluxo: 'enviar', estado: 'escolher', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await entrarComo(pagina, telefone ? 'familia' : 'medica', `${CASA}/enviar`)
      await ver(pagina.getByRole('heading', { name: /Escolha o documento em PDF|Enviar documento/ }))
    },
  },
  {
    fluxo: 'enviar', estado: 'previa', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await entrarComo(pagina, telefone ? 'familia' : 'medica', `${CASA}/enviar`)
      await pagina.locator('input[type=file]').setInputFiles(pdfDaCena())
      await ver(pagina.getByRole('heading', { name: 'Confira antes de enviar' }))
      await papelPronto(pagina)
    },
  },
  {
    fluxo: 'laudo', estado: 'lendo', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await enviarACena(pagina, telefone)
      await avancarRelogio(9_500)
      await ver(pagina.getByRole('heading', { name: 'Lendo a página 2 de 2' }), 20_000)
      // A página 2 termina uns segundos depois (duplo/cenarios.ts, segundaPaginaDaCena). No telefone a leitura não
      // mostra o papel: esperar por ele deixava a leitura acabar, e a captura saía igual à da conferência.
      if (!telefone) await papelPronto(pagina)
    },
    // Ainda lendo na hora da captura: senão a captura não é deste estado.
    async conferir({ pagina }) {
      await ver(pagina.getByRole('heading', { name: 'Lendo a página 2 de 2' }), 1_000)
    },
  },
  {
    fluxo: 'laudo', estado: 'conferencia-da-cena', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await abrirOLaudo(pagina, 'cena', telefone ? 'familia' : 'medica')
      await ver(pagina.getByRole('heading', { name: '2 valores para conferir' }))
      await papelPronto(pagina)
    },
  },
  {
    fluxo: 'laudo', estado: 'valor-guardado', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await abrirOLaudo(pagina, 'cena', telefone ? 'familia' : 'medica')
      await campoDoValor(pagina).fill('5,1')
      await campoDoValor(pagina).press('Enter')
      // Guardado o valor, a vez passa ao seguinte (o nome que o leitor não reconheceu).
      await ver(pagina.getByRole('button', { name: 'Guardar sem gráfico' }))
      await pagina.waitForTimeout(400)
    },
  },
  {
    fluxo: 'laudo', estado: 'pronto-para-confirmar', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await abrirOLaudo(pagina, 'cena', telefone ? 'familia' : 'medica')
      await campoDoValor(pagina).fill('5,1')
      await campoDoValor(pagina).press('Enter')
      await ver(pagina.getByRole('button', { name: 'Guardar sem gráfico' }))
      await pagina.getByRole('button', { name: 'Guardar sem gráfico' }).click()
      await ver(pagina.getByText(/^GAMA GT: guardado sem gráfico/))
    },
  },
  {
    fluxo: 'laudo', estado: 'conferido', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await abrirOLaudo(pagina, 'cena', telefone ? 'familia' : 'medica')
      await campoDoValor(pagina).fill('5,1')
      await campoDoValor(pagina).press('Enter')
      await pagina.getByRole('button', { name: 'Guardar sem gráfico' }).click()
      await ver(pagina.getByText(/^GAMA GT: guardado sem gráfico/))
      await pagina.getByRole('button', { name: /^Confirmar laudo/ }).click()
      await ver(pagina.getByRole('heading', { name: 'Laudo conferido' }))
      await pagina.waitForTimeout(1200)
    },
  },
  {
    fluxo: 'laudo', estado: 'pagina-inteira-em-duvida', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await abrirOLaudo(pagina, 'pagina-inteira', telefone ? 'familia' : 'medica')
      await ver(pagina.getByRole('heading', { name: '17 valores para conferir' }))
    },
  },
  {
    fluxo: 'laudo', estado: 'da-familia-para-a-medica', conta: 'medica',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', `${CASA}/laudo/${DOC.outubro}`)
      await ver(pagina.getByRole('button', { name: 'Conferir também' }))
      await papelPronto(pagina)
    },
  },
  {
    fluxo: 'laudo', estado: 'registro-a-mao', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await abrirOLaudo(pagina, 'sem-leitura', telefone ? 'familia' : 'medica')
      await ver(pagina.getByRole('heading', { name: 'O leitor não conseguiu ler' }))
    },
  },
  {
    fluxo: 'laudo', estado: 'recusado', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await proximoEnvio('recusado')
      await enviarACena(pagina, telefone)
      await avancarRelogio(3_000)
      await ver(pagina.getByRole('heading', { name: 'O arquivo não foi aceito' }), 20_000)
    },
  },

  // Exames
  {
    fluxo: 'exames', estado: 'lista', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await entrarComo(pagina, telefone ? 'familia' : 'medica', `${CASA}/exames`)
      await ver(pagina.getByRole('link', { name: 'Colesterol total', exact: true }))
      await pagina.waitForTimeout(400)
    },
  },
  {
    fluxo: 'exames', estado: 'lista-resumo-ao-passar-o-mouse', conta: 'medica', so: 'computador',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', `${CASA}/exames`)
      await ver(pagina.getByRole('link', { name: 'Colesterol total', exact: true }))
      await pagina.waitForTimeout(400)
      const linha = pagina.locator('li').filter({ has: pagina.getByRole('link', { name: 'Colesterol total', exact: true }) }).first()
      const ponto = await linha.locator('svg circle').nth(1).boundingBox()
      if (ponto) await pagina.mouse.move(ponto.x + ponto.width / 2, ponto.y + ponto.height / 2)
      await ver(pagina.locator('[data-resumo-do-ponto]'))
    },
    mouse: true,
  },
  {
    fluxo: 'exames', estado: 'grafico', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await abrirOGrafico(pagina, telefone)
    },
  },
  {
    fluxo: 'exames', estado: 'resumo-ao-passar-o-mouse', conta: 'medica', so: 'computador',
    async fazer({ pagina }) {
      await reiniciar()
      await abrirOGrafico(pagina, false)
      const ponto = await pagina.locator('figure svg g[role="button"]').nth(1).boundingBox()
      if (ponto) await pagina.mouse.move(ponto.x + ponto.width / 2, ponto.y + ponto.height / 2)
      await ver(pagina.locator('[data-resumo-do-ponto]'))
    },
    mouse: true,
  },
  {
    fluxo: 'exames', estado: 'ponto-aberto', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await abrirOGrafico(pagina, telefone)
      if (telefone) await pagina.getByRole('button', { name: /17\/10\/2023/ }).first().click()
      else await pagina.locator('figure svg g[role="button"]').nth(1).click()
      await ver(pagina.getByRole('dialog', { name: '17/10/2023' }))
    },
    soAJanela: 'telefone',
  },
  {
    fluxo: 'exames', estado: 'baixar', conta: 'medica (familia no telefone)',
    async fazer({ pagina, telefone }) {
      await reiniciar()
      await abrirOGrafico(pagina, telefone, 'Hemoglobina glicada (HbA1c)')
      const data = telefone ? '17/10/2023' : '12/08/2024'
      if (telefone) await pagina.getByRole('button', { name: new RegExp(data.replace(/\//g, '\\/')) }).first().click()
      else await pagina.getByRole('group', { name: /^Gráfico de hemoglobina glicada/ }).getByRole('button', { name: new RegExp(`coleta em ${data.replace(/\//g, '\\/')}`) }).click()
      await pagina.getByRole('dialog', { name: data }).getByRole('button', { name: 'Baixar o laudo' }).click()
      await ver(pagina.getByRole('dialog', { name: `Baixar o laudo de ${data}` }))
    },
    soAJanela: 'telefone',
  },
  {
    fluxo: 'exames', estado: 'vazio', conta: 'medica',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', `/c/${CASSIANA}/exames`)
      await pagina.waitForTimeout(1200)
    },
  },

  // Escola
  {
    fluxo: 'escola', estado: 'casa', conta: 'escola',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'escola', `${CASA}/escola`)
      await ver(pagina.getByRole('link', { name: 'Nova observação' }))
      await pagina.waitForTimeout(500)
    },
  },
  {
    fluxo: 'escola', estado: 'aviso-com-ciente', conta: 'escola',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'escola', `${CASA}/escola`)
      await pagina.getByRole('button', { name: 'Marcar ciente do aviso da família' }).click()
      await ver(pagina.getByText(/Você marcou ciente/))
      await pagina.mouse.move(1, 1)
    },
  },
  {
    fluxo: 'escola', estado: 'observacao', conta: 'escola',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'escola', `${CASA}/escola/observacao`)
      await ver(pagina.getByRole('textbox').first())
    },
  },
  {
    fluxo: 'escola', estado: 'lista-de-observacoes', conta: 'escola',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'escola', `${CASA}/escola/observacao?ver=todas`)
      await pagina.waitForTimeout(1200)
    },
  },
  {
    fluxo: 'escola', estado: 'vazio', conta: 'escola',
    async fazer({ pagina }) {
      await reiniciar()
      await pagina.route('**/api/v1/children/*/school', (rota) =>
        rota.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ sobre: null, alertas: [], observacoes: [] }) }),
      )
      await entrarComo(pagina, 'escola', `${CASA}/escola`)
      await ver(pagina.getByText(/^Nenhum aviso para a escola\./))
    },
  },

  // Não encontramos
  {
    fluxo: 'nao-encontrado', estado: 'endereco-que-nao-existe', conta: 'medica',
    async fazer({ pagina }) {
      await reiniciar()
      await entrarComo(pagina, 'medica', '/um-endereco-que-nao-existe')
      await pagina.waitForTimeout(1200)
    },
  },
]

// ---------------------------------------------------------------------------------------------
// A volta: um navegador, um tamanho de cada vez, uma tela de cada vez
// ---------------------------------------------------------------------------------------------

const navegador = await chromium.launch({ channel: 'chrome' })
const CABECA_DO_INDICE = 'arquivo\trota\tconta\testado'
const indice = []
const falhas = []
let capturas = 0

try {
  for (const tamanho of TAMANHOS) {
    const pasta = path.join(SAIDA, tamanho.nome)
    mkdirSync(pasta, { recursive: true })
    for (const estado of ESTADOS) {
      const nome = `${estado.fluxo}-${estado.estado}`
      if (SO && !SO.has(nome)) continue
      if (estado.so === 'telefone' && !tamanho.telefone) continue
      if (estado.so === 'computador' && tamanho.telefone) continue
      const contexto = await navegador.newContext({
        viewport: { width: tamanho.largura, height: tamanho.altura },
        deviceScaleFactor: 1,
        isMobile: tamanho.telefone,
        hasTouch: tamanho.telefone,
        locale: 'pt-BR',
        timezoneId: 'America/Sao_Paulo',
      })
      const pagina = await contexto.newPage()
      try {
        await estado.fazer({ pagina, telefone: tamanho.telefone })
        // O ponteiro sai de cima do que foi clicado, menos nas telas em que ele é o assunto.
        if (!estado.mouse && !tamanho.telefone) await pagina.mouse.move(1, 1)
        await pagina.waitForTimeout(350)
        const arquivo = `${nome}.png`
        if (process.env.MEDIR) {
          // Onde acaba a folha do passo da vez (ou a primeira folha), e a altura da página, para conferir a rolagem.
          const medida = await pagina.evaluate(() => {
            const folha = document.querySelector('main li.aceso section, main section, main form')
            return { pagina: document.documentElement.scrollHeight, janela: innerHeight, fimDaFolha: folha ? Math.round(folha.getBoundingClientRect().bottom) : null }
          })
          console.log(`  ${JSON.stringify(medida)}`)
        }
        const soAJanela = estado.soAJanela === true || (estado.soAJanela === 'telefone' && tamanho.telefone)
        await pagina.screenshot({ path: path.join(pasta, arquivo), fullPage: !soAJanela })
        if (estado.conferir) await estado.conferir({ pagina, telefone: tamanho.telefone })
        const rota = new URL(pagina.url())
        indice.push(`${tamanho.nome}/${arquivo}\t${rota.pathname}${rota.search.replace(/[?&]parado=1/, '')}\t${estado.conta}\t${estado.estado}`)
        capturas++
        console.log(`${tamanho.nome} ${nome}`)
      } catch (erro) {
        falhas.push(`${tamanho.nome} ${nome}: ${erro instanceof Error ? erro.message.split('\n')[0] : String(erro)}`)
        console.error(`FALHOU ${tamanho.nome} ${nome}`)
      } finally {
        await contexto.close()
      }
    }
  }
} finally {
  await navegador.close()
  mkdirSync(SAIDA, { recursive: true })
  // Uma volta parcial (SO_ESTES, SO_TAMANHOS) troca só as linhas das capturas que refez.
  const caminhoDoIndice = path.join(SAIDA, 'indice.txt')
  const refeitas = new Set(indice.map((linha) => linha.split('\t')[0]))
  const antes = existsSync(caminhoDoIndice)
    ? readFileSync(caminhoDoIndice, 'utf8').split('\n').slice(1).filter((linha) => linha && !refeitas.has(linha.split('\t')[0]))
    : []
  const linhas = [...antes, ...indice].sort()
  writeFileSync(caminhoDoIndice, `${[CABECA_DO_INDICE, ...linhas].join('\n')}\n`, 'utf8')
}

console.log(`${capturas} capturas em ${SAIDA}`)
if (falhas.length > 0) {
  console.error(`Não capturadas (${falhas.length}):\n${falhas.join('\n')}`)
  process.exit(1)
}
