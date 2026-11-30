// O arquivo escolhido, enquanto está no aparelho: a prévia das páginas (endereços blob:) e o que a tela mostra dele.
// Depois do envio, a mesma tela segue o documento: o papel da leitura vem daqui, sem pedir a página ao back (cada
// pedido de página fica no registro de acessos da família). Só na memória da aba: quem recarrega ou volta outro dia
// vê a página pelo back. Sai junto com a conta (aoSair): nada de uma conta fica para a próxima no mesmo navegador.
import { aoSair } from '../../api/aoSair.ts'
import { enderecoDaImagem, lerPdf } from './previa.ts'

export interface ArquivoNoAparelho {
  nome: string
  tamanho: number
  /** Nulo: não deu para contar no aparelho. */
  paginas: number | null
  /** Uma por página; nula quando a página não tem prévia no aparelho. */
  imagens: (string | null)[]
}

const ENVIADOS = new Map<string, ArquivoNoAparelho>()

/** Lê o PDF escolhido e monta a prévia de cada página. */
export async function prepararPrevia(arquivo: File): Promise<ArquivoNoAparelho> {
  const lido = lerPdf(new Uint8Array(await arquivo.arrayBuffer()))
  const imagens = await Promise.all(lido.imagens.map((imagem) => (imagem ? enderecoDaImagem(imagem) : Promise.resolve(null))))
  return { nome: arquivo.name, tamanho: arquivo.size, paginas: lido.paginas, imagens }
}

/**
 * A prévia que a tela pode mostrar: antes do envio, a do arquivo escolhido; depois, só a quem pode ver as páginas do
 * documento. A memória da aba nunca passa por cima da liberação da família.
 */
export function previaParaQuemOlha(local: ArquivoNoAparelho | null, documentId: string | null, podeVer: boolean): ArquivoNoAparelho | null {
  return documentId === null || podeVer ? local : null
}

/** Guarda a prévia com o documento que nasceu do envio. */
export function guardarComODocumento(documentId: string, arquivo: ArquivoNoAparelho): void {
  ENVIADOS.set(documentId, arquivo)
}

export function arquivoDoDocumento(documentId: string): ArquivoNoAparelho | null {
  return ENVIADOS.get(documentId) ?? null
}

/** A prévia que não vai mais ser usada: libera a memória das imagens. */
export function descartarPrevia(arquivo: ArquivoNoAparelho | null): void {
  for (const endereco of arquivo?.imagens ?? []) if (endereco) URL.revokeObjectURL(endereco)
}

/** O documento saiu (descartado): a prévia dele sai da memória da aba. */
export function esquecerDocumento(documentId: string): void {
  descartarPrevia(ENVIADOS.get(documentId) ?? null)
  ENVIADOS.delete(documentId)
}

aoSair(() => {
  for (const arquivo of ENVIADOS.values()) descartarPrevia(arquivo)
  ENVIADOS.clear()
})
