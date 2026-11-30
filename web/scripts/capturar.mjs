// Guarda capturas de tela em capturas/, para revisão visual, com o Chrome instalado no sistema.
// Uso: com `npm run dev` rodando, `npm run capturar -- <pasta-de-roteiros>`.
// Sem pasta, ou com a pasta sem roteiro, termina dizendo que não há o que capturar.
//
// Cada roteiro é um arquivo .mjs na pasta indicada:
//
//   export const telas = ['pc', 'celular']   // opcional; sem isso, roda nas duas
//   export default async function ({ pagina, foto, BASE, tela }) {
//     await pagina.goto(BASE)
//     await foto('inicio')                   // foto('inicio', { inteira: true }) pega a página toda
//   }
//
// Cada captura vira capturas/<roteiro>-<tela>-<rótulo>.png.
// Erro no console da página, erro de script na página ou roteiro que quebra fazem o comando falhar.
import { existsSync, mkdirSync, readdirSync, statSync } from 'node:fs'
import { basename, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const BASE = process.env.BASE ?? 'http://localhost:5173'
const SAIDA = fileURLToPath(new URL('../capturas/', import.meta.url))
const TELAS = { pc: { width: 1440, height: 900 }, celular: { width: 390, height: 844 } }

const argumento = process.argv[2]
if (!argumento) {
  console.log('Nenhuma pasta de roteiros indicada: não há o que capturar.')
  console.log('Uso: npm run capturar -- <pasta-de-roteiros>')
  process.exit(0)
}

const pasta = resolve(argumento)
if (!existsSync(pasta) || !statSync(pasta).isDirectory()) {
  console.error(`A pasta de roteiros não existe: ${pasta}`)
  process.exit(1)
}

const roteiros = readdirSync(pasta)
  .filter((nome) => nome.endsWith('.mjs'))
  .sort()
  .map((nome) => join(pasta, nome))
if (roteiros.length === 0) {
  console.log(`Nenhum roteiro .mjs em ${pasta}: não há o que capturar.`)
  process.exit(0)
}

// Só carrega o Playwright quando há o que capturar.
const { chromium } = await import('@playwright/test')
mkdirSync(SAIDA, { recursive: true })
const navegador = await chromium.launch({ channel: 'chrome' })
const erros = []
let capturas = 0

try {
  for (const arquivo of roteiros) {
    const nome = basename(arquivo, '.mjs')
    const modulo = await import(pathToFileURL(arquivo).href)
    if (typeof modulo.default !== 'function') {
      erros.push(`${nome}: o arquivo não exporta uma função como default`)
      continue
    }
    for (const tela of modulo.telas ?? Object.keys(TELAS)) {
      const rotulo = `${nome}-${tela}`
      if (!TELAS[tela]) {
        erros.push(`${rotulo}: tela desconhecida; use ${Object.keys(TELAS).join(' ou ')}`)
        continue
      }
      const contexto = await navegador.newContext({ viewport: TELAS[tela], deviceScaleFactor: 2, locale: 'pt-BR' })
      const pagina = await contexto.newPage()
      pagina.on('console', (m) => m.type() === 'error' && erros.push(`${rotulo}: ${m.text()}`))
      pagina.on('pageerror', (e) => erros.push(`${rotulo}: ${e.message}`))
      const foto = async (nomeDaFoto, opcoes = {}) => {
        await pagina.waitForTimeout(350)
        await pagina.screenshot({ path: join(SAIDA, `${rotulo}-${nomeDaFoto}.png`), fullPage: opcoes.inteira ?? false })
        capturas++
      }
      try {
        await modulo.default({ pagina, foto, BASE, tela })
      } catch (e) {
        erros.push(`${rotulo}: o roteiro quebrou: ${e instanceof Error ? e.message : String(e)}`)
      } finally {
        await contexto.close()
      }
    }
  }
} finally {
  await navegador.close()
}

if (erros.length) {
  console.error(`Erros (${erros.length}):\n` + erros.join('\n'))
  process.exit(1)
}
console.log(`${capturas} captura(s) em ${SAIDA}`)
