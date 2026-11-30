import { describe, expect, it } from 'vitest'
import { lerPng, pdfDeExemplo } from './pdfDeExemplo.ts'
import { crc32, lerPdf, pngComDados, valorDaChave } from './previa.ts'

/** zlib sem compressão (blocos "stored"), para o teste montar PNG sem biblioteca. */
function zlibGuardado(dados: Uint8Array): Uint8Array {
  const blocos: number[] = [0x78, 0x01]
  for (let i = 0; i < dados.length || i === 0; i += 65_535) {
    const parte = dados.subarray(i, i + 65_535)
    const ultimo = i + 65_535 >= dados.length
    blocos.push(ultimo ? 1 : 0, parte.length & 0xff, parte.length >> 8, ~parte.length & 0xff, (~parte.length >> 8) & 0xff, ...parte)
  }
  let a = 1
  let b = 0
  for (const x of dados) {
    a = (a + x) % 65_521
    b = (b + a) % 65_521
  }
  blocos.push((b >> 8) & 0xff, b & 0xff, (a >> 8) & 0xff, a & 0xff)
  return new Uint8Array(blocos)
}

/** Um PNG de teste: linhas de uma cor só, filtro zero. */
function pngDeTeste(largura: number, altura: number, cor: number): Uint8Array {
  const linhas = new Uint8Array((largura * 3 + 1) * altura)
  for (let y = 0; y < altura; y++) linhas.fill(cor, y * (largura * 3 + 1) + 1, (y + 1) * (largura * 3 + 1))
  return pngComDados(largura, altura, 3, zlibGuardado(linhas))
}

describe('a prévia do PDF no aparelho', () => {
  it('conta as páginas e tira a imagem de cada uma, na ordem', () => {
    const primeira = pngDeTeste(4, 6, 200)
    const segunda = pngDeTeste(5, 7, 10)
    const pdf = pdfDeExemplo([primeira, segunda], 'Laudo Quelvara laudo01')
    const lido = lerPdf(pdf)
    expect(lido.paginas).toBe(2)
    expect(lido.imagens.map((i) => i?.tipo)).toEqual(['image/png', 'image/png'])
    // O PNG remontado é o mesmo arquivo: os dados do PDF são os do PNG.
    const [a, b] = lido.imagens
    expect(a?.tipo === 'image/png' ? Array.from(a.bytes) : null).toEqual(Array.from(primeira))
    expect(b?.tipo === 'image/png' ? lerPng(b.bytes).largura : null).toBe(5)
  })

  it('o título vai no começo do arquivo, onde o servidor falso procura a pista do cenário', () => {
    const pdf = pdfDeExemplo([pngDeTeste(2, 2, 0)], 'Laudo Quelvara laudo01')
    const comeco = String.fromCharCode(...pdf.subarray(0, 200))
    expect(comeco).toContain('laudo01')
  })

  it('JPEG vai como está, e imagem sem formato conhecido fica sem prévia', () => {
    const jpeg = [0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 0xff, 0xd9]
    const montar = (objeto: string, dados: number[]) => {
      const cabeca = `%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n3 0 obj << /Type /Page /Parent 2 0 R /Resources << /XObject << /X 4 0 R >> >> >> endobj\n4 0 obj ${objeto} /Length ${dados.length} >>\nstream\n`
      const fim = '\nendstream\nendobj\ntrailer << /Root 1 0 R >>\n%%EOF'
      return new Uint8Array([...new TextEncoder().encode(cabeca), ...dados, ...new TextEncoder().encode(fim)])
    }
    const comJpeg = lerPdf(montar('<< /Subtype /Image /Width 1 /Height 1 /Filter /DCTDecode', jpeg))
    expect(comJpeg.paginas).toBe(1)
    expect(comJpeg.imagens[0]?.tipo === 'image/jpeg' ? Array.from(comJpeg.imagens[0].bytes) : null).toEqual(jpeg)
    const semPrevia = lerPdf(montar('<< /Subtype /Image /Width 1 /Height 1 /Filter /JPXDecode', [1, 2, 3]))
    expect(semPrevia).toEqual({ paginas: 1, imagens: [null] })
  })

  it('arquivo que não é PDF não quebra a tela', () => {
    expect(lerPdf(new TextEncoder().encode('não é pdf'))).toEqual({ paginas: null, imagens: [] })
    expect(lerPdf(new Uint8Array(0))).toEqual({ paginas: null, imagens: [] })
  })

  it('lê valores de dicionário aninhados', () => {
    const d = '<< /Resources << /XObject << /Im1 5 0 R >> >> /Contents 6 0 R /Kids [4 0 R 7 0 R] /Type /Page >>'
    expect(valorDaChave(d, 'Resources')).toBe('<< /XObject << /Im1 5 0 R >> >>')
    expect(valorDaChave(d, 'Contents')).toBe('6 0 R')
    expect(valorDaChave(d, 'Kids')).toBe('[4 0 R 7 0 R]')
    expect(valorDaChave(d, 'Type')).toBe('/Page')
    expect(valorDaChave(d, 'Nada')).toBeNull()
  })

  it('o CRC dos blocos do PNG é o padrão', () => {
    expect(crc32(new TextEncoder().encode('IEND'))).toBe(0xae426082)
  })
})
