// Falha se achar travessão ou meia-risca (U+2012 a U+2015) em qualquer arquivo de texto do front.
// Regra do projeto: nenhum texto com travessão. O hífen comum pode.
// Anda pela pasta web/ inteira (src, maquetes, contrato, duplo, e2e, scripts e a raiz);
// só pula as pastas geradas da lista IGNORAR.
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, extname } from 'node:path'
import { fileURLToPath } from 'node:url'

const RAIZ = fileURLToPath(new URL('..', import.meta.url))
// hook.cache.json é o cache do gancho de design (.impeccable): guarda trechos de outros arquivos, não é texto do projeto.
const IGNORAR = new Set(['node_modules', 'dist', 'test-results', 'playwright-report', 'capturas', 'hook.cache.json'])
const TEXTO = new Set(['.ts', '.tsx', '.css', '.html', '.md', '.mjs', '.json', '.svg'])
// Montado por código, para este arquivo não conter os caracteres que ele procura.
const PROIBIDO = new RegExp(`[${String.fromCharCode(0x2012)}-${String.fromCharCode(0x2015)}]`)

const achados = []
function andar(pasta) {
  for (const nome of readdirSync(pasta)) {
    if (IGNORAR.has(nome)) continue
    const caminho = join(pasta, nome)
    if (statSync(caminho).isDirectory()) andar(caminho)
    else if (TEXTO.has(extname(nome)) && nome !== 'package-lock.json') {
      readFileSync(caminho, 'utf8').split('\n').forEach((linha, i) => {
        if (PROIBIDO.test(linha)) achados.push(`${caminho}:${i + 1}: ${linha.trim().slice(0, 100)}`)
      })
    }
  }
}
andar(RAIZ)
if (achados.length) {
  console.error(`Travessão encontrado em ${achados.length} linha(s):\n` + achados.join('\n'))
  process.exit(1)
}
console.log('Nenhum travessão encontrado.')
