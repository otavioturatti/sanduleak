// Guardas das regras de desenho e de linguagem que o olho esquece (web/src/LEIA.md, "Regras que valem em todo o
// código"; web/maquetes/LEIA.md, "Regras de desenho"). Anda por web/src e falha com:
//   sombra   box-shadow, text-shadow ou drop-shadow, no CSS ou em estilo escrito no código (só "none" passa);
//   degrade  linear-, radial- ou conic-gradient fora do céu gerado (src/estilo/gerado/ceu.css);
//   emoji    qualquer emoji, em qualquer arquivo de src;
//   cor      cor escrita à mão no CSS (hexadecimal, rgb(), hsl() e afins, nome de cor), fora de onde os tokens nascem
//            (src/estilo/tokens.css e src/estilo/gerado/); o resto usa var(--...);
//   palavra  palavra que interpreta valor de exame ou que o produto não usa, em texto de tela: "alto", "baixo",
//            "alterado", "normal" (e as flexões), "fora da curva", "estrelinha".
// Texto de tela é: toda cadeia de src/textos e dos textos.ts das telas; no TSX, o texto entre as marcas, os atributos
// de texto (rotulo, titulo, aria-label, alt...) e as cadeias com espaço ou letra maiúscula (código como 'normal',
// o estado do ponto do fio, fica de fora). Arquivos de teste não entram na regra das palavras.
//
// Exceção só com motivo, na lista EXCECOES abaixo. A que marca "a corrigir" é violação de hoje numa pasta de outro
// dono, deixada para quem cuida dela. Exceção que não acha mais nada vira aviso: tire da lista.
//
//   node scripts/conferir-regras.mjs
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { extname, join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const WEB = fileURLToPath(new URL('..', import.meta.url))
const SRC = join(WEB, 'src')
const IGNORAR = new Set(['node_modules'])
const EXTENSOES = new Set(['.ts', '.tsx', '.css', '.json', '.md', '.html', '.svg'])

/** Onde as cores nascem: aqui cor escrita à mão é o próprio token. */
const ONDE_OS_TOKENS_NASCEM = ['src/estilo/tokens.css', 'src/estilo/gerado/']
/** O céu é desenhado pelo gerador das maquetes (maquetes/geradores/gerar-ceu.py); degradê ali é desenho de estrela. */
const CEU_GERADO = 'src/estilo/gerado/ceu.css'

/**
 * { regra, arquivo, trecho, motivo, aCorrigir? }: perdoa a violação da regra naquele arquivo, na linha que contém o
 * trecho. Com aCorrigir, é dívida de hoje, numa pasta de outro dono.
 */
const EXCECOES = []

// ---------------------------------------------------------------------------------------------------------------

const NOMES_DE_COR = new Set(
  (
    'aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood ' +
    'cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray ' +
    'darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen ' +
    'darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue ' +
    'firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew ' +
    'hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan ' +
    'lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray ' +
    'lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue ' +
    'mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred ' +
    'midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid ' +
    'palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple ' +
    'rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue ' +
    'slateblue slategray slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white ' +
    'whitesmoke yellow yellowgreen'
  ).split(' '),
)
/** Propriedades em que um nome solto pode ser cor (fora delas, "white" seria outra coisa, como em white-space). */
const PROPRIEDADE_DE_COR = /(^|-)(color|background|border|outline|fill|stroke|shadow|decoration|rule|caret|accent|scrollbar)/

// Emoji: pictograma (menos ©, ® e ™, que são letra de texto) e bandeira.
const EMOJI = /(?![\u00A9\u00AE\u2122])\p{Extended_Pictographic}|\p{Regional_Indicator}|\uFE0F/u

// As palavras, com flexão e inteiras: "embaixo", "altura" e "normalmente" (de costume) não entram. "Alto" e "baixo"
// de lugar na tela ("no alto", "do alto", "para o alto") também não: lá a palavra não fala de valor.
const LETRA = '\\p{L}\\p{N}'
const PALAVRAS = new RegExp(
  `(?<![${LETRA}])(alt[oa]s?|baix[oa]s?|alterad[oa]s?|normal|normais|fora da curva|estrelinhas?)(?![${LETRA}])`,
  'giu',
)
const DE_LUGAR = /(?:^|[^\p{L}])(?:no|do|ao|pelo|o)\s+$/iu

/** Atributos do JSX que viram texto na tela ou para o leitor de tela. */
const ATRIBUTOS_DE_TEXTO =
  'rotulo|titulo|texto|textoCarregando|ajuda|apoio|apoio2|apoioEncolhido|dica|nota|erro|detalhe|motivo|contagem|lido|' +
  'referencia|rotuloDaReferencia|legenda|pendencia|papel|nome|nomeCurto|nomeDaPagina|principal|alt|title|placeholder|' +
  'aria-label|aria-description|aria-roledescription|aria-valuetext'
const ATRIBUTO = new RegExp(`(?:^|[\\s{])(?:${ATRIBUTOS_DE_TEXTO})=(?:"([^"]*)"|'([^']*)'|\\{\\s*(?:'([^']*)'|"([^"]*)"|\`([^\`]*)\`)\\s*\\})`, 'g')

const achados = []
const usadas = new Set()

function caminhoDoProjeto(caminho) {
  return relative(WEB, caminho).split(sep).join('/')
}

function perdoada(regra, arquivo, linha) {
  const i = EXCECOES.findIndex((e) => e.regra === regra && e.arquivo === arquivo && linha.includes(e.trecho))
  if (i < 0) return false
  usadas.add(i)
  return true
}

const vistos = new Set()

function acusar(regra, arquivo, numero, linha, oQue) {
  // A mesma linha pode ser lida duas vezes (atributo do JSX e cadeia solta): conta uma.
  const chave = `${arquivo}:${numero}:${regra}`
  if (vistos.has(chave)) return
  vistos.add(chave)
  if (perdoada(regra, arquivo, linha)) return
  achados.push(`${arquivo}:${numero}  [${regra}] ${oQue}  ${linha.trim().slice(0, 110)}`)
}

/** O número da linha de uma posição do texto. */
function linhaDe(texto, posicao) {
  let n = 1
  for (let i = 0; i < posicao; i += 1) if (texto.charCodeAt(i) === 10) n += 1
  return n
}

/** Tira os comentários do CSS mantendo as quebras de linha (os números de linha continuam certos). */
function semComentarios(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, (comentario) => comentario.replace(/[^\n]/g, ' '))
}

function conferirCss(arquivo, texto) {
  const linhas = texto.split('\n')
  const limpo = semComentarios(texto)
  const linhasLimpas = limpo.split('\n')
  linhasLimpas.forEach((linha, i) => {
    const original = linhas[i] ?? ''
    for (const achado of linha.matchAll(/\b(box-shadow|text-shadow)\s*:\s*([^;}]*)/g)) {
      if (achado[2].trim() !== 'none') acusar('sombra', arquivo, i + 1, original, achado[1])
    }
    if (/drop-shadow\(/.test(linha)) acusar('sombra', arquivo, i + 1, original, 'drop-shadow')
    if (/(?:repeating-)?(?:linear|radial|conic)-gradient\(/.test(linha) && arquivo !== CEU_GERADO) {
      acusar('degrade', arquivo, i + 1, original, 'degradê')
    }
  })

  if (ONDE_OS_TOKENS_NASCEM.some((lugar) => arquivo === lugar || arquivo.startsWith(lugar))) return
  // Só os blocos de declaração (os mais de dentro): o seletor (#raiz, :hover) nunca é lido como valor.
  for (const bloco of limpo.matchAll(/\{([^{}]*)\}/g)) {
    const inicioDoBloco = (bloco.index ?? 0) + 1
    let deslocamento = 0
    for (const declaracao of bloco[1].split(';')) {
      const posicao = inicioDoBloco + deslocamento
      deslocamento += declaracao.length + 1
      const doisPontos = declaracao.indexOf(':')
      if (doisPontos < 0) continue
      const propriedade = declaracao.slice(0, doisPontos).trim().toLowerCase()
      const valor = declaracao.slice(doisPontos + 1)
      const numero = linhaDe(limpo, posicao + declaracao.search(/\S/))
      const original = linhas[numero - 1] ?? declaracao
      const hexa = /#[0-9a-fA-F]{3,8}\b/.exec(valor)
      if (hexa) acusar('cor', arquivo, numero, original, hexa[0])
      const funcao = /\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/i.exec(valor)
      if (funcao) acusar('cor', arquivo, numero, original, `${funcao[1]}()`)
      if (PROPRIEDADE_DE_COR.test(propriedade) || propriedade.startsWith('--')) {
        const nome = valor
          .split(/[^a-zA-Z-]+/)
          .find((palavra) => !palavra.startsWith('--') && NOMES_DE_COR.has(palavra.toLowerCase()))
        if (nome) acusar('cor', arquivo, numero, original, nome)
      }
    }
  }
}

/** As cadeias de um trecho de código, com a linha de cada uma. Em `...${x}...`, só as partes fixas. */
function cadeiasDe(texto) {
  const cadeias = []
  const padrao = /'((?:\\.|[^'\\\n])*)'|"((?:\\.|[^"\\\n])*)"|`((?:\\.|[^`\\])*)`/g
  for (const achado of texto.matchAll(padrao)) {
    const conteudo = (achado[1] ?? achado[2] ?? achado[3] ?? '').replace(/\$\{[^}]*\}/g, ' ')
    cadeias.push({ conteudo, numero: linhaDe(texto, achado.index ?? 0) })
  }
  return cadeias
}

function ehTextoDeTela(arquivo) {
  return arquivo.startsWith('src/textos/') || arquivo.endsWith('/textos.ts')
}

function conferirPalavras(arquivo, texto) {
  const linhas = texto.split('\n')
  const olhar = (conteudo, numero) => {
    for (const achado of conteudo.matchAll(PALAVRAS)) {
      const palavra = achado[1]
      const antes = conteudo.slice(0, achado.index ?? 0)
      if (/^(alt|baix)[oa]s?$/i.test(palavra) && DE_LUGAR.test(antes)) continue
      acusar('palavra', arquivo, numero, linhas[numero - 1] ?? conteudo, `"${palavra}"`)
      return
    }
  }
  // Sem os comentários de código: eles explicam a regra e podem citar a palavra proibida.
  const semNotas = texto.replace(/\/\*[\s\S]*?\*\//g, (c) => c.replace(/[^\n]/g, ' ')).replace(/(^|[^:'"`\\])\/\/.*$/gm, '$1')
  const semImportacoes = semNotas.replace(/^\s*(import|export)\b[^\n]*\bfrom\s+['"][^'"]+['"]/gm, (l) => l.replace(/[^\n]/g, ' '))

  if (ehTextoDeTela(arquivo)) {
    for (const { conteudo, numero } of cadeiasDe(semImportacoes)) olhar(conteudo, numero)
    return
  }
  if (!arquivo.endsWith('.tsx')) return
  // Texto entre as marcas do JSX (sem chaves: o que está entre chaves é código).
  // O > que fecha uma marca vem depois do nome, de um atributo ou de uma chave; o de uma conta (x > 1) vem depois de
  // espaço, e o de uma seta (=>), depois de =.
  for (const achado of semImportacoes.matchAll(/(?<=[\p{L}\p{N}"'}/])>([^<>{}]+)</gu)) {
    const conteudo = achado[1]
    if (!/\p{L}/u.test(conteudo) || /=|;|&&|\|\||`/.test(conteudo)) continue
    olhar(conteudo, linhaDe(semImportacoes, (achado.index ?? 0) + 1))
  }
  for (const achado of semImportacoes.matchAll(ATRIBUTO)) {
    const conteudo = (achado[1] ?? achado[2] ?? achado[3] ?? achado[4] ?? achado[5] ?? '').replace(/\$\{[^}]*\}/g, ' ')
    olhar(conteudo, linhaDe(semImportacoes, achado.index ?? 0))
  }
  // Cadeias soltas que parecem frase (com espaço ou maiúscula); 'normal' sozinho é código.
  for (const { conteudo, numero } of cadeiasDe(semImportacoes)) {
    if (/\s/.test(conteudo.trim()) || /\p{Lu}/u.test(conteudo)) olhar(conteudo, numero)
  }
}

function conferirCodigo(arquivo, texto) {
  texto.split('\n').forEach((linha, i) => {
    const sombra = /\b(boxShadow|textShadow)\s*:\s*['"`]?([^'"`,}]*)/.exec(linha)
    if ((sombra && sombra[2].trim() !== 'none') || /drop-shadow\(/.test(linha)) acusar('sombra', arquivo, i + 1, linha, 'sombra no estilo')
    if (/(?:repeating-)?(?:linear|radial|conic)-gradient\(/.test(linha)) acusar('degrade', arquivo, i + 1, linha, 'degradê no estilo')
  })
}

function andar(pasta) {
  for (const nome of readdirSync(pasta)) {
    if (IGNORAR.has(nome)) continue
    const caminho = join(pasta, nome)
    if (statSync(caminho).isDirectory()) {
      andar(caminho)
      continue
    }
    if (!EXTENSOES.has(extname(nome))) continue
    const arquivo = caminhoDoProjeto(caminho)
    const texto = readFileSync(caminho, 'utf8').replace(/\r\n/g, '\n')
    texto.split('\n').forEach((linha, i) => {
      const achado = EMOJI.exec(linha)
      if (achado) acusar('emoji', arquivo, i + 1, linha, achado[0])
    })
    const extensao = extname(nome)
    const teste = /\.test\.tsx?$/.test(nome)
    if (extensao === '.css') conferirCss(arquivo, texto)
    if ((extensao === '.ts' || extensao === '.tsx') && !teste) {
      conferirCodigo(arquivo, texto)
      conferirPalavras(arquivo, texto)
    }
  }
}

andar(SRC)

const sobrando = EXCECOES.filter((_, i) => !usadas.has(i))
for (const e of sobrando) console.warn(`Aviso: a exceção "${e.regra}" em ${e.arquivo} ("${e.trecho}") não acha mais nada; tire da lista.`)
const aCorrigir = EXCECOES.filter((e, i) => e.aCorrigir && usadas.has(i))
if (aCorrigir.length) console.warn(`Aviso: ${aCorrigir.length} exceção(ões) marcadas "a corrigir" ainda valem (ver EXCECOES).`)

if (achados.length) {
  console.error(`As regras do sistema falharam em ${achados.length} ponto(s):\n${achados.join('\n')}`)
  console.error('\nCorrija, ou ponha a exceção com o motivo em scripts/conferir-regras.mjs (EXCECOES).')
  process.exit(1)
}
console.log('Regras do sistema em dia: sem sombra, degradê, emoji, cor fora dos tokens nem palavra que interpreta valor.')
