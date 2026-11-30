// Um PDF de exemplo, só para teste: cada página é uma imagem PNG embutida do jeito que o PDF guarda imagem com o
// mesmo zlib do PNG (FlateDecode com Predictor 15), sem decodificar nada. Serve aos testes de previa.ts e aos roteiros
// de ponta a ponta, que enviam "o PDF da cena" montado com as páginas do acervo fictício (duplo/acervo).
// O título vai no começo do arquivo: é por ele que o servidor falso reconhece o cenário ("laudo01" vira a cena).

export interface PngLido {
  largura: number
  altura: number
  /** 1 (cinza) ou 3 (RGB). */
  cores: 1 | 3
  /** Os blocos IDAT juntos: o zlib das linhas com o filtro do PNG. */
  zlib: Uint8Array
}

const ASSINATURA_DO_PNG = [137, 80, 78, 71, 13, 10, 26, 10]

function juntar(partes: readonly Uint8Array[]): Uint8Array {
  const total = partes.reduce((soma, p) => soma + p.length, 0)
  const saida = new Uint8Array(total)
  let onde = 0
  for (const parte of partes) {
    saida.set(parte, onde)
    onde += parte.length
  }
  return saida
}

function inteiro32(bytes: Uint8Array, onde: number): number {
  return ((bytes[onde] ?? 0) * 2 ** 24 + ((bytes[onde + 1] ?? 0) << 16) + ((bytes[onde + 2] ?? 0) << 8) + (bytes[onde + 3] ?? 0)) >>> 0
}

/** Lê o cabeçalho e os dados de um PNG de 8 bits, cinza ou RGB, sem entrelaçar. Outro tipo dá erro. */
export function lerPng(png: Uint8Array): PngLido {
  if (!ASSINATURA_DO_PNG.every((b, i) => png[i] === b)) throw new Error('não é PNG')
  let onde = 8
  let largura = 0
  let altura = 0
  let cores: 1 | 3 = 3
  const dados: Uint8Array[] = []
  while (onde + 8 <= png.length) {
    const tamanho = inteiro32(png, onde)
    const tipo = String.fromCharCode(...png.subarray(onde + 4, onde + 8))
    const corpo = png.subarray(onde + 8, onde + 8 + tamanho)
    if (tipo === 'IHDR') {
      largura = inteiro32(corpo, 0)
      altura = inteiro32(corpo, 4)
      const bits = corpo[8]
      const tipoDeCor = corpo[9]
      const entrelacado = corpo[12]
      if (bits !== 8 || entrelacado !== 0 || (tipoDeCor !== 0 && tipoDeCor !== 2)) throw new Error('PNG fora do formato do exemplo')
      cores = tipoDeCor === 0 ? 1 : 3
    } else if (tipo === 'IDAT') {
      dados.push(corpo)
    } else if (tipo === 'IEND') {
      break
    }
    onde += 12 + tamanho
  }
  return { largura, altura, cores, zlib: juntar(dados) }
}

const texto = (s: string) => new TextEncoder().encode(s)

/**
 * Monta o PDF: uma página A4 por imagem, a imagem ocupando a página. `titulo` só com letras sem acento
 * (vai como string do PDF, sem escapar).
 */
export function pdfDeExemplo(paginas: readonly Uint8Array[], titulo: string): Uint8Array {
  const pngs = paginas.map(lerPng)
  const objetos: Uint8Array[][] = []
  const kids = pngs.map((_, i) => `${4 + i * 3} 0 R`).join(' ')
  objetos.push([texto(`<< /Title (${titulo}) /Producer (Sanduleak, documento ficticio para teste) >>`)])
  objetos.push([texto('<< /Type /Catalog /Pages 3 0 R >>')])
  objetos.push([texto(`<< /Type /Pages /Kids [${kids}] /Count ${pngs.length} >>`)])
  pngs.forEach((png, i) => {
    const pagina = 4 + i * 3
    const espaco = png.cores === 3 ? '/DeviceRGB' : '/DeviceGray'
    objetos.push([
      texto(
        `<< /Type /Page /Parent 3 0 R /MediaBox [0 0 595 842] /Resources << /XObject << /Im${i + 1} ${pagina + 1} 0 R >> >> /Contents ${pagina + 2} 0 R >>`,
      ),
    ])
    objetos.push([
      texto(
        `<< /Type /XObject /Subtype /Image /Width ${png.largura} /Height ${png.altura} /ColorSpace ${espaco} /BitsPerComponent 8 ` +
          `/Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors ${png.cores} /BitsPerComponent 8 /Columns ${png.largura} >> ` +
          `/Length ${png.zlib.length} >>\nstream\n`,
      ),
      png.zlib,
      texto('\nendstream'),
    ])
    const desenho = `q 595 0 0 842 0 0 cm /Im${i + 1} Do Q`
    objetos.push([texto(`<< /Length ${desenho.length} >>\nstream\n${desenho}\nendstream`)])
  })

  const partes: Uint8Array[] = [texto('%PDF-1.4\n%ÿÿÿÿ\n')]
  let tamanho = partes[0]?.length ?? 0
  const posicoes: number[] = []
  objetos.forEach((corpo, i) => {
    posicoes.push(tamanho)
    const bloco = juntar([texto(`${i + 1} 0 obj\n`), ...corpo, texto('\nendobj\n')])
    partes.push(bloco)
    tamanho += bloco.length
  })
  const xref = [
    'xref',
    `0 ${objetos.length + 1}`,
    '0000000000 65535 f ',
    ...posicoes.map((p) => `${String(p).padStart(10, '0')} 00000 n `),
    'trailer',
    `<< /Size ${objetos.length + 1} /Root 2 0 R /Info 1 0 R >>`,
    'startxref',
    String(tamanho),
    '%%EOF',
    '',
  ].join('\n')
  partes.push(texto(xref))
  return juntar(partes)
}
