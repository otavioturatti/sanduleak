// O aplicativo é uma página só para computador e telefone: o arranjo muda em 720 px.
// O CSS decide quase tudo por @media; este gancho é para o que muda de comportamento, não de desenho
// (o tamanho de leitura do papel no visor, a folha da conta).
import { useSyncExternalStore } from 'react'

export const LARGURA_DO_TELEFONE = 720
export type Arranjo = 'computador' | 'telefone'

const CONSULTA = `(max-width: ${LARGURA_DO_TELEFONE - 0.02}px)`

function assinar(avisar: () => void): () => void {
  if (typeof matchMedia === 'undefined') return () => undefined
  const lista = matchMedia(CONSULTA)
  lista.addEventListener('change', avisar)
  return () => lista.removeEventListener('change', avisar)
}

function arranjoAgora(): Arranjo {
  if (typeof matchMedia === 'undefined') return 'computador'
  return matchMedia(CONSULTA).matches ? 'telefone' : 'computador'
}

export function useArranjo(): Arranjo {
  return useSyncExternalStore(assinar, arranjoAgora, () => 'computador')
}

/**
 * Verdadeiro quando a janela tem até `altura` px de altura. Para o que muda de comportamento numa janela baixa (a
 * constelação reduzida de criar o histórico); o desenho continua no CSS, por @media (max-height).
 */
export function useJanelaBaixa(altura: number): boolean {
  const consulta = `(max-height: ${altura}px)`
  return useSyncExternalStore(
    (avisar) => {
      if (typeof matchMedia === 'undefined') return () => undefined
      const lista = matchMedia(consulta)
      lista.addEventListener('change', avisar)
      return () => lista.removeEventListener('change', avisar)
    },
    () => (typeof matchMedia === 'undefined' ? false : matchMedia(consulta).matches),
    () => false,
  )
}

function assinarAJanela(avisar: () => void): () => void {
  if (typeof window === 'undefined') return () => undefined
  window.addEventListener('resize', avisar)
  return () => window.removeEventListener('resize', avisar)
}

/** A altura da janela, acompanhando quando ela muda (contagens que dependem do que cabe na tela). */
export function useAlturaDaJanela(): number {
  return useSyncExternalStore(
    assinarAJanela,
    () => (typeof window === 'undefined' ? 900 : window.innerHeight),
    () => 900,
  )
}
