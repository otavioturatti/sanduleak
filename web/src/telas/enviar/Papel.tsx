// O papel do laudo no visor. Enquanto o arquivo está no aparelho (antes do envio, e durante a leitura na mesma aba),
// a página vem da prévia local, sem pedir nada ao back. Fora disso, a imagem de cada página é pedida uma vez ao back
// (cada pedido fica no registro de acessos da família). A prévia local só aparece a quem pode ver a página: a memória
// da aba nunca passa por cima da liberação da família. Nada é marcado no papel.
import type { ReactNode } from 'react'
import { useImagemDaPagina } from '../../api/consultas.ts'
import { Visor } from '../../ui/index.ts'
import { previaParaQuemOlha, type ArquivoNoAparelho } from './noAparelho.ts'
import { PREVIA } from './textos.ts'

export interface PropsDoPapel {
  /** Nulo antes do envio: só a prévia local existe. */
  documentId: string | null
  local: ArquivoNoAparelho | null
  /** A prévia local ainda está sendo lida. */
  abrindoLocal?: boolean
  pagina: number
  totalDePaginas: number
  aoTrocarPagina?: (pagina: number) => void
  /** Quem olha pode ver a página no back, e ela já existe (o leitor já preparou a imagem). */
  podeBuscar: boolean
  /** Quem olha pode ver as páginas deste documento (antes do envio, o arquivo é da própria pessoa). */
  podeVer: boolean
  /** O que é o papel, depois de "Página 1": "do laudo do Laboratório Quelvara, como foi enviado". */
  descricao: string
  dica?: ReactNode
  rodapeDaTelaCheia?: ReactNode
  /** O que dizer quando não há página para mostrar. */
  semPagina?: ReactNode
  className?: string
}

export function Papel({
  documentId,
  local,
  abrindoLocal,
  pagina,
  totalDePaginas,
  aoTrocarPagina,
  podeBuscar,
  podeVer,
  descricao,
  dica,
  rodapeDaTelaCheia,
  semPagina,
  className,
}: PropsDoPapel) {
  const previa = previaParaQuemOlha(local, documentId, podeVer)
  const daPrevia = previa?.imagens[pagina - 1] ?? null
  const temPrevia = previa !== null && previa.imagens.length > 0
  const doBack = useImagemDaPagina(documentId ?? '', pagina, documentId !== null && podeBuscar && daPrevia === null)
  const src = daPrevia ?? doBack.data ?? null
  let falha: ReactNode = semPagina
  if (abrindoLocal) falha = PREVIA.lendoArquivo
  else if (previa !== null && !temPrevia && (documentId === null || !podeBuscar)) falha = PREVIA.semPrevia
  else if (doBack.isError) falha = PREVIA.naoVeio
  else if (documentId !== null && podeBuscar && src === null) falha = undefined
  return (
    <Visor
      className={className}
      chave={documentId ?? previa?.nome ?? 'arquivo'}
      src={src}
      alt={`Página ${pagina} ${descricao}`}
      pagina={pagina}
      totalDePaginas={Math.max(1, totalDePaginas)}
      aoTrocarPagina={totalDePaginas > 1 ? aoTrocarPagina : undefined}
      dica={dica}
      falha={falha}
      rodapeDaTelaCheia={rodapeDaTelaCheia}
    />
  )
}
