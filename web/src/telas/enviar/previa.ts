// A prévia do PDF no aparelho, antes de ele sair (regra do Arthur: o papel vem do arquivo escolhido, sem chamada ao
// back). Sem biblioteca de PDF: o navegador não desenha PDF numa imagem, então a prévia tira de cada página a imagem
// que o PDF já traz (o laudo escaneado ou fotografado, o caso comum). JPEG vai como está; a imagem em zlib vira um PNG
// com os mesmos dados. Página só de texto e desenho, sem imagem, fica sem prévia, e a tela diz isso.
// Conta também as páginas, para "PDF, 2 páginas, 412 KB".

/** A imagem de uma página, pronta para o navegador (`jpeg`, `png`) ou ainda crua (zlib sem o filtro do PNG). */
export type ImagemDaPagina =
  | { tipo: 'image/jpeg' | 'image/png'; bytes: Uint8Array }
  | { tipo: 'cru'; largura: number; altura: number; cores: 1 | 3; zlib: Uint8Array }

export interface LeituraDoPdf {
  /** Nulo: não deu para contar (PDF com a lista de páginas comprimida). */
  paginas: number | null
  /** Uma por página, na ordem; nula quando a página não traz imagem que o navegador abra. */
  imagens: (ImagemDaPagina | null)[]
}

interface Objeto {
  dicionario: string
  /** Onde começam e acabam os dados do stream no arquivo, quando o objeto tem stream. */
  stream: { de: number; ate: number } | null
}

/** Texto do arquivo com um caractere por byte, para as posições do texto serem as dos bytes. */
function comoTexto(bytes: Uint8Array): string {
  let saida = ''
  for (let i = 0; i < bytes.length; i += 0x8000) saida += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  return saida
}

/** O valor bruto de uma chave num dicionário: outro dicionário, uma lista, uma referência ou um token. */
export function valorDaChave(dicionario: string, chave: string): string | null {
  const achado = new RegExp(`/${chave}(?![A-Za-z0-9])`).exec(dicionario)
  if (!achado) return null
  let i = achado.index + achado[0].length
  while (i < dicionario.length && /\s/.test(dicionario[i] ?? '')) i++
  const inicio = i
  if (dicionario.startsWith('<<', i) || dicionario[i] === '[') {
    const abre = dicionario[i] === '[' ? '[' : '<<'
    const fecha = abre === '[' ? ']' : '>>'
    let nivel = 0
    while (i < dicionario.length) {
      if (dicionario.startsWith(abre, i)) {
        nivel++
        i += abre.length
      } else if (dicionario.startsWith(fecha, i)) {
        nivel--
        i += fecha.length
        if (nivel === 0) return dicionario.slice(inicio, i)
      } else i++
    }
    return null
  }
  const referencia = /^(\d+)\s+(\d+)\s+R/.exec(dicionario.slice(i))
  if (referencia) return referencia[0]
  const token = /^\/?[^\s/<>[\]()]+/.exec(dicionario.slice(i))
  return token ? token[0] : null
}

function numeroDaReferencia(valor: string | null): number | null {
  const achado = valor === null ? null : /^(\d+)\s+\d+\s+R$/.exec(valor.trim())
  return achado ? Number(achado[1]) : null
}

function referencias(lista: string): number[] {
  return Array.from(lista.matchAll(/(\d+)\s+\d+\s+R/g), (m) => Number(m[1]))
}

/** Percorre os objetos do arquivo em ordem, pulando os dados dos streams (que podem ter qualquer byte). */
function lerObjetos(bytes: Uint8Array, conteudo: string): Map<number, Objeto> {
  const objetos = new Map<number, Objeto>()
  const cabeca = /(\d+)\s+(\d+)\s+obj\b/g
  let achado: RegExpExecArray | null
  while ((achado = cabeca.exec(conteudo)) !== null) {
    const numero = Number(achado[1])
    const corpo = cabeca.lastIndex
    const fimDoObjeto = conteudo.indexOf('endobj', corpo)
    const palavraStream = conteudo.indexOf('stream', corpo)
    const temStream = palavraStream !== -1 && (fimDoObjeto === -1 || palavraStream < fimDoObjeto) && conteudo[palavraStream - 1] !== 'd'
    if (!temStream) {
      objetos.set(numero, { dicionario: conteudo.slice(corpo, fimDoObjeto === -1 ? undefined : fimDoObjeto), stream: null })
      if (fimDoObjeto === -1) break
      cabeca.lastIndex = fimDoObjeto + 6
      continue
    }
    const dicionario = conteudo.slice(corpo, palavraStream)
    let de = palavraStream + 6
    if (conteudo[de] === '\r') de++
    if (conteudo[de] === '\n') de++
    const tamanhoDireto = valorDaChave(dicionario, 'Length')
    let tamanho = tamanhoDireto !== null && /^\d+$/.test(tamanhoDireto) ? Number(tamanhoDireto) : null
    const refDoTamanho = numeroDaReferencia(tamanhoDireto)
    if (tamanho === null && refDoTamanho !== null) {
      // O tamanho mora noutro objeto, que pode vir depois: procura "n 0 obj <número> endobj".
      const outro = new RegExp(`(?:^|\\s)${refDoTamanho}\\s+\\d+\\s+obj\\s*(\\d+)\\s*endobj`).exec(conteudo)
      tamanho = outro ? Number(outro[1]) : null
    }
    let ate = tamanho !== null && de + tamanho <= bytes.length ? de + tamanho : conteudo.indexOf('endstream', de)
    if (ate === -1) ate = bytes.length
    objetos.set(numero, { dicionario, stream: { de, ate } })
    const depois = conteudo.indexOf('endobj', ate)
    if (depois === -1) break
    cabeca.lastIndex = depois + 6
  }
  return objetos
}

function dicionarioDe(objetos: Map<number, Objeto>, valor: string | null): string | null {
  if (valor === null) return null
  if (valor.startsWith('<<')) return valor
  const numero = numeroDaReferencia(valor)
  return numero === null ? null : (objetos.get(numero)?.dicionario ?? null)
}

const ehPagina = (dicionario: string) => /\/Type\s*\/Page(?![A-Za-z])/.test(dicionario)
const ehArvore = (dicionario: string) => /\/Type\s*\/Pages(?![A-Za-z])/.test(dicionario)

/** As páginas na ordem do documento, pela árvore que sai do catálogo; sem ela, na ordem do arquivo. */
function paginasEmOrdem(objetos: Map<number, Objeto>, conteudo: string): number[] {
  const raiz = /\/Root\s+(\d+)\s+\d+\s+R/.exec(conteudo)
  const catalogo = raiz ? objetos.get(Number(raiz[1])) : undefined
  const topo = catalogo ? numeroDaReferencia(valorDaChave(catalogo.dicionario, 'Pages')) : null
  const ordem: number[] = []
  const vistos = new Set<number>()
  const descer = (numero: number) => {
    if (vistos.has(numero) || vistos.size > 10_000) return
    vistos.add(numero)
    const objeto = objetos.get(numero)
    if (!objeto) return
    if (ehArvore(objeto.dicionario)) {
      const filhos = valorDaChave(objeto.dicionario, 'Kids')
      for (const filho of filhos ? referencias(filhos) : []) descer(filho)
    } else if (ehPagina(objeto.dicionario)) ordem.push(numero)
  }
  if (topo !== null) descer(topo)
  if (ordem.length > 0) return ordem
  return [...objetos.entries()].filter(([, o]) => ehPagina(o.dicionario) && !ehArvore(o.dicionario)).map(([n]) => n)
}

/** Os recursos da página: os dela ou, se não tiver, os herdados da árvore. */
function recursosDaPagina(objetos: Map<number, Objeto>, pagina: string): string | null {
  let dicionario: string | null = pagina
  for (let nivel = 0; dicionario !== null && nivel < 32; nivel++) {
    const proprios = dicionarioDe(objetos, valorDaChave(dicionario, 'Resources'))
    if (proprios !== null) return proprios
    dicionario = dicionarioDe(objetos, valorDaChave(dicionario, 'Parent'))
  }
  return null
}

function imagemDoObjeto(bytes: Uint8Array, objeto: Objeto): ImagemDaPagina | null {
  const d = objeto.dicionario
  if (!objeto.stream || !/\/Subtype\s*\/Image/.test(d)) return null
  const dados = bytes.subarray(objeto.stream.de, objeto.stream.ate)
  const filtro = valorDaChave(d, 'Filter')?.replace(/[[\]\s]/g, '') ?? ''
  if (filtro === '/DCTDecode') return { tipo: 'image/jpeg', bytes: dados }
  if (filtro !== '/FlateDecode') return null
  const largura = Number(valorDaChave(d, 'Width'))
  const altura = Number(valorDaChave(d, 'Height'))
  const bits = Number(valorDaChave(d, 'BitsPerComponent') ?? '8')
  const espaco = valorDaChave(d, 'ColorSpace') ?? ''
  const cores = espaco === '/DeviceGray' ? 1 : espaco === '/DeviceRGB' ? 3 : null
  if (cores === null || bits !== 8 || !(largura > 0) || !(altura > 0)) return null
  const parametros = valorDaChave(d, 'DecodeParms')
  const preditor = parametros ? Number(valorDaChave(parametros, 'Predictor') ?? '1') : 1
  // Preditor do PNG (10 a 15): os dados já são as linhas de um PNG, com o filtro de cada uma.
  if (preditor >= 10) return { tipo: 'image/png', bytes: pngComDados(largura, altura, cores, dados) }
  if (preditor !== 1) return null
  return { tipo: 'cru', largura, altura, cores, zlib: dados }
}

/** A maior imagem da página (o laudo inteiro, e não o logotipo do laboratório). */
function imagemDaPagina(bytes: Uint8Array, objetos: Map<number, Objeto>, pagina: string): ImagemDaPagina | null {
  const recursos = recursosDaPagina(objetos, pagina)
  const lista = recursos === null ? null : dicionarioDe(objetos, valorDaChave(recursos, 'XObject'))
  if (lista === null) return null
  let melhor: { area: number; imagem: ImagemDaPagina } | null = null
  const candidatos = referencias(lista)
  for (const numero of candidatos) {
    const objeto = objetos.get(numero)
    if (!objeto) continue
    // Um formulário (Form XObject) pode trazer a imagem dentro dele: olha um nível.
    const dentro = /\/Subtype\s*\/Form/.test(objeto.dicionario)
      ? dicionarioDe(objetos, valorDaChave(dicionarioDe(objetos, valorDaChave(objeto.dicionario, 'Resources')) ?? '', 'XObject'))
      : null
    const numeros = dentro ? referencias(dentro) : [numero]
    for (const n of numeros) {
      const candidato = objetos.get(n)
      if (!candidato) continue
      const imagem = imagemDoObjeto(bytes, candidato)
      if (!imagem) continue
      const area = Number(valorDaChave(candidato.dicionario, 'Width')) * Number(valorDaChave(candidato.dicionario, 'Height'))
      if (!melhor || area > melhor.area) melhor = { area: Number.isFinite(area) ? area : 0, imagem }
    }
  }
  return melhor?.imagem ?? null
}

/** Lê o PDF escolhido: quantas páginas tem e a imagem de cada uma. Nunca lança erro: o que não entende vira nulo. */
export function lerPdf(bytes: Uint8Array): LeituraDoPdf {
  try {
    const conteudo = comoTexto(bytes)
    if (!conteudo.startsWith('%PDF')) return { paginas: null, imagens: [] }
    const objetos = lerObjetos(bytes, conteudo)
    const paginas = paginasEmOrdem(objetos, conteudo)
    if (paginas.length === 0) return { paginas: null, imagens: [] }
    return {
      paginas: paginas.length,
      imagens: paginas.map((n) => {
        const pagina = objetos.get(n)
        return pagina ? imagemDaPagina(bytes, objetos, pagina.dicionario) : null
      }),
    }
  } catch {
    return { paginas: null, imagens: [] }
  }
}

// ---------------------------------------------------------------------------------------------
// PNG: os dados em zlib do PDF, embrulhados nos blocos do PNG
// ---------------------------------------------------------------------------------------------

const TABELA_CRC = (() => {
  const tabela = new Uint32Array(256)
  for (let n = 0; n < 256; n++) {
    let c = n
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1
    tabela[n] = c >>> 0
  }
  return tabela
})()

export function crc32(bytes: Uint8Array): number {
  let c = 0xffffffff
  for (const b of bytes) c = (TABELA_CRC[(c ^ b) & 0xff] ?? 0) ^ (c >>> 8)
  return (c ^ 0xffffffff) >>> 0
}

function bloco(tipo: string, dados: Uint8Array): Uint8Array {
  const saida = new Uint8Array(12 + dados.length)
  const visao = new DataView(saida.buffer)
  visao.setUint32(0, dados.length)
  for (let i = 0; i < 4; i++) saida[4 + i] = tipo.charCodeAt(i)
  saida.set(dados, 8)
  visao.setUint32(8 + dados.length, crc32(saida.subarray(4, 8 + dados.length)))
  return saida
}

/** Um PNG de 8 bits (cinza ou RGB) com os dados já em zlib, linha a linha com o filtro do PNG. */
export function pngComDados(largura: number, altura: number, cores: 1 | 3, zlib: Uint8Array): Uint8Array {
  const cabecalho = new Uint8Array(13)
  const visao = new DataView(cabecalho.buffer)
  visao.setUint32(0, largura)
  visao.setUint32(4, altura)
  cabecalho[8] = 8
  cabecalho[9] = cores === 1 ? 0 : 2
  const partes = [new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]), bloco('IHDR', cabecalho), bloco('IDAT', zlib), bloco('IEND', new Uint8Array(0))]
  const saida = new Uint8Array(partes.reduce((s, p) => s + p.length, 0))
  let onde = 0
  for (const parte of partes) {
    saida.set(parte, onde)
    onde += parte.length
  }
  return saida
}

async function passarPor(dados: Uint8Array, transformacao: CompressionStream | DecompressionStream): Promise<Uint8Array> {
  const resposta = new Response(new Blob([dados as BlobPart]).stream().pipeThrough(transformacao))
  return new Uint8Array(await resposta.arrayBuffer())
}

/**
 * O endereço local (blob:) da imagem, para o visor. A imagem crua passa pelo zlib do próprio navegador: abre, ganha
 * o filtro zero em cada linha e fecha de novo, para virar PNG. Nulo quando o navegador não tem como fazer isso.
 */
export async function enderecoDaImagem(imagem: ImagemDaPagina): Promise<string | null> {
  if (imagem.tipo !== 'cru') return URL.createObjectURL(new Blob([imagem.bytes as BlobPart], { type: imagem.tipo }))
  if (typeof DecompressionStream === 'undefined' || typeof CompressionStream === 'undefined') return null
  try {
    const linhas = await passarPor(imagem.zlib, new DecompressionStream('deflate'))
    const porLinha = imagem.largura * imagem.cores
    if (linhas.length < porLinha * imagem.altura) return null
    const filtradas = new Uint8Array((porLinha + 1) * imagem.altura)
    for (let y = 0; y < imagem.altura; y++) filtradas.set(linhas.subarray(y * porLinha, (y + 1) * porLinha), y * (porLinha + 1) + 1)
    const zlib = await passarPor(filtradas, new CompressionStream('deflate'))
    const png = pngComDados(imagem.largura, imagem.altura, imagem.cores, zlib)
    return URL.createObjectURL(new Blob([png as BlobPart], { type: 'image/png' }))
  } catch {
    return null
  }
}
