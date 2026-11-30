// Copia para o aplicativo o que vem pronto da marca (identidade/marca) e do sistema aprovado (web/maquetes):
// as duas fontes, os ícones, o desenho da pipa, da estrela e da palavra, as cores e cantos, e o céu.
// Uma fonte só: quem muda a marca ou o sistema muda lá e roda `npm run marca`. Nada do que este script escreve
// é editado à mão.
//
//   npm run marca                 copia (só escreve o que mudou)
//   npm run marca -- --conferir   só confere: falha se alguma cópia estiver diferente da origem
//
// Texto (CSS, SVG, manifesto) é comparado sem olhar o fim de linha: num clone do Windows com core.autocrlf, a
// origem ou a cópia chegam com CRLF e o conteúdo é o mesmo. O que este script escreve sai sempre com LF.
// Fonte e imagem continuam comparadas byte a byte.
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, extname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const WEB = fileURLToPath(new URL('..', import.meta.url))
const MARCA = join(WEB, '..', 'identidade', 'marca')
const MAQUETES = join(WEB, 'maquetes')
const GERADO = join(WEB, 'src', 'estilo', 'gerado')
const PUBLICO = join(WEB, 'public')
const CONFERIR = process.argv.includes('--conferir')

const AVISO = 'Cópia gerada por scripts/copiar-marca.mjs (npm run marca); não editar à mão.'

/** Arquivos copiados como estão: [origem, destino]. */
const COPIAS = [
  [join(MARCA, 'fonte', 'SanduleakRedonda-Regular.woff2'), join(PUBLICO, 'fontes', 'SanduleakRedonda-Regular.woff2')],
  // A Inter vem da dependência já instalada; só o recorte latino, que cobre o português.
  [
    join(WEB, 'node_modules', '@fontsource-variable', 'inter', 'files', 'inter-latin-wght-normal.woff2'),
    join(PUBLICO, 'fontes', 'inter-latin-wght-normal.woff2'),
  ],
  ...[
    'favicon.ico',
    'favicon.svg',
    'apple-touch-icon.png',
    'icone-app-192.png',
    'icone-app-512.png',
    'icone-maskable-512.png',
    'site.webmanifest',
  ].map((nome) => [join(MARCA, 'icones', nome), join(PUBLICO, 'icones', nome)]),
]

/** O desenho de cada elemento da marca, usado como máscara: a cor é a do texto de quem o usa. */
const MASCARAS = {
  pipa: join(MARCA, 'elementos', 'sanduleak-pipa.svg'),
  estrela: join(MARCA, 'elementos', 'sanduleak-estrela.svg'),
  palavra: join(MARCA, 'svg', 'sanduleak-palavra.svg'),
}

/** SVG mínimo em uma cor, sem título nem fundo, como faz maquetes/ideias/gerar-base.py. */
function svgLimpo(caminho) {
  let s = readFileSync(caminho, 'utf8')
  const viewBox = /viewBox="([^"]+)"/.exec(s)?.[1]
  if (!viewBox) throw new Error(`Sem viewBox: ${caminho}`)
  s = s
    .replace(/<title>[\s\S]*?<\/title>/g, '')
    .replace(/<rect[^>]*\/>/g, '')
    .replace(/fill="[^"]*"/g, 'fill="#000"')
    .replace(/\s(role|aria-label|width|height)="[^"]*"/g, '')
    .replace(/\s+/g, ' ')
    .trim()
  return { viewBox, svg: s }
}

/** data: URI legível: aspas simples nos atributos (a dupla fecharia o url("...") do CSS). */
function uri(svg) {
  const codificado = encodeURIComponent(svg.replace(/"/g, "'"))
    .replace(/%20/g, ' ')
    .replace(/%3D/g, '=')
    .replace(/%3A/g, ':')
    .replace(/%2F/g, '/')
    .replace(/%3B/g, ';')
    .replace(/%2C/g, ',')
  return `data:image/svg+xml,${codificado}`
}

function cssDasMascaras() {
  const linhas = Object.entries(MASCARAS).map(([nome, caminho]) => {
    const { viewBox, svg } = svgLimpo(caminho)
    const [, , largura, altura] = viewBox.split(/\s+/)
    return `  --mascara-${nome}: url("${uri(svg)}");\n  --proporcao-${nome}: ${largura} / ${altura};`
  })
  return `/* ${AVISO}\n   Origem: identidade/marca (elementos e svg). */\n:root {\n${linhas.join('\n')}\n}\n`
}

/** O primeiro bloco :root de um arquivo de estilo, sem as chaves. */
function raizDe(caminho) {
  // Num clone com CRLF, o bloco começaria com um CR solto e o gerado ganharia uma linha em branco a mais.
  const texto = readFileSync(caminho, 'utf8').replace(/\r\n/g, '\n')
  const achado = /:root\s*\{([\s\S]*?)\n\}/.exec(texto)
  if (!achado) throw new Error(`Sem bloco :root em ${caminho}`)
  return achado[1].replace(/^\n+/, '').replace(/\s+$/, '')
}

function cssDosTokens() {
  const base = raizDe(join(MAQUETES, 'ideias', 'base.css'))
  const fio = raizDe(join(MAQUETES, 'fio.css'))
  return (
    `/* ${AVISO}\n` +
    '   Origem: web/maquetes/ideias/base.css (cores e letras da marca) e web/maquetes/fio.css (campo, cantos, fio). */\n' +
    `:root {\n${base}\n\n${fio}\n}\n`
  )
}

function cssDoCeu() {
  const ceu = readFileSync(join(MAQUETES, 'ceu.css'), 'utf8')
  return `/* ${AVISO}\n   Origem: web/maquetes/ceu.css, sem mudança. */\n${ceu}`
}

const GERADOS = [
  [join(GERADO, 'tokens.css'), cssDosTokens],
  [join(GERADO, 'marca.css'), cssDasMascaras],
  [join(GERADO, 'ceu.css'), cssDoCeu],
]

const diferentes = []
let escritos = 0

/** Arquivos de texto: o fim de linha não conta na comparação. */
const TEXTO = new Set(['.css', '.svg', '.webmanifest', '.json', '.txt', '.html'])

function comLF(conteudo) {
  return Buffer.from(conteudo.toString('utf8').replace(/\r\n/g, '\n'), 'utf8')
}

function igual(destino, conteudo) {
  if (!existsSync(destino)) return false
  const atual = readFileSync(destino)
  if (TEXTO.has(extname(destino))) return comLF(atual).equals(comLF(conteudo))
  return Buffer.compare(atual, conteudo) === 0
}

function gravar(destino, conteudo) {
  if (igual(destino, conteudo)) return
  if (CONFERIR) {
    diferentes.push(relative(WEB, destino))
    return
  }
  mkdirSync(dirname(destino), { recursive: true })
  writeFileSync(destino, conteudo)
  escritos += 1
}

for (const [origem, destino] of COPIAS) {
  if (!existsSync(origem)) throw new Error(`Origem não encontrada: ${origem}`)
  const conteudo = readFileSync(origem)
  if (CONFERIR || !igual(destino, conteudo)) {
    if (CONFERIR) gravar(destino, conteudo)
    else {
      mkdirSync(dirname(destino), { recursive: true })
      copyFileSync(origem, destino)
      escritos += 1
    }
  }
}
// A origem (maquetes, num clone com CRLF) pode trazer CRLF: o gerado sai sempre com LF.
for (const [destino, montar] of GERADOS) gravar(destino, comLF(Buffer.from(montar(), 'utf8')))

if (CONFERIR) {
  if (diferentes.length) {
    console.error(`Cópias da marca desatualizadas (rode npm run marca):\n${diferentes.join('\n')}`)
    process.exit(1)
  }
  console.log('Cópias da marca em dia.')
} else {
  console.log(escritos ? `Marca copiada: ${escritos} arquivo(s) atualizado(s).` : 'Marca já estava em dia.')
}
