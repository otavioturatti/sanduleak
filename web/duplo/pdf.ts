// PDF só de texto, escrito à mão (cópia do Downloads/SimplePdf.cs do back): Helvetica, Latin-1, A4,
// até 48 linhas por página, sem compressão. Serve à linha do tempo em PDF e à cópia limpa fictícia.

const LINHAS_POR_PAGINA = 48
const MAXIMO = 85
const RECUO = '      '

/** Quebra a linha em pedaços de até 85 caracteres, nas palavras, com recuo na continuação (SimplePdf.Wrap). */
function quebrar(linha: string): string[] {
  const saida: string[] = []
  let atual = ''
  for (const palavra of linha.split(' ')) {
    let pedaco = palavra
    while (pedaco.length > MAXIMO - RECUO.length) {
      if (atual.length > 0) {
        saida.push(atual)
        atual = RECUO
      }
      const espaco = MAXIMO - atual.length
      saida.push(atual + pedaco.slice(0, espaco))
      atual = RECUO
      pedaco = pedaco.slice(espaco)
    }
    if (atual.length > 0 && atual.length + 1 + pedaco.length > MAXIMO) {
      saida.push(atual)
      atual = RECUO
    }
    if (atual.length > 0 && atual !== RECUO) atual += ' '
    atual += pedaco
  }
  saida.push(atual)
  return saida
}

/** Só Latin-1 imprimível; parênteses e barra invertida escapados; o resto vira "?". */
function escapar(texto: string): string {
  let saida = ''
  for (const c of texto) {
    if (c === '(' || c === ')' || c === '\\') saida += `\\${c}`
    else {
      const codigo = c.codePointAt(0) ?? 0
      saida += (codigo >= 0x20 && codigo <= 0x7e) || (codigo >= 0xa0 && codigo <= 0xff) ? c : '?'
    }
  }
  return saida
}

function conteudo(titulo: string | null, linhas: readonly string[]): string {
  let texto = 'BT\n/F1 10 Tf\n14 TL\n50 800 Td\n'
  if (titulo !== null) texto += `/F1 14 Tf\n(${escapar(titulo)}) Tj\nT*\nT*\n/F1 10 Tf\n`
  for (const linha of linhas) texto += `(${escapar(linha)}) Tj\nT*\n`
  return `${texto}ET`
}

export function escreverPdf(titulo: string, linhas: readonly string[]): Uint8Array {
  const todas = linhas.flatMap(quebrar)
  const paginas: string[][] = []
  for (let i = 0; i < todas.length; i += LINHAS_POR_PAGINA) paginas.push(todas.slice(i, i + LINHAS_POR_PAGINA))
  if (paginas.length === 0) paginas.push([])

  const objetos = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    `<< /Type /Pages /Kids [${paginas.map((_, i) => `${4 + i * 2} 0 R`).join(' ')}] /Count ${paginas.length} >>`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
  ]
  paginas.forEach((pagina, i) => {
    const fluxo = conteudo(i === 0 ? titulo : null, pagina)
    objetos.push(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents ${5 + i * 2} 0 R >>`,
    )
    objetos.push(`<< /Length ${Buffer.byteLength(fluxo, 'latin1')} >>\nstream\n${fluxo}\nendstream`)
  })

  let pdf = '%PDF-1.4\n'
  const posicoes: number[] = []
  objetos.forEach((objeto, i) => {
    posicoes.push(Buffer.byteLength(pdf, 'latin1'))
    pdf += `${i + 1} 0 obj\n${objeto}\nendobj\n`
  })
  const xref = Buffer.byteLength(pdf, 'latin1')
  pdf += `xref\n0 ${objetos.length + 1}\n0000000000 65535 f \n`
  for (const posicao of posicoes) pdf += `${String(posicao).padStart(10, '0')} 00000 n \n`
  pdf += `trailer\n<< /Size ${objetos.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(pdf, 'latin1')
}
