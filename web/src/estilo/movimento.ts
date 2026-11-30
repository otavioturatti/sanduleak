// "Menos movimento": no sistema da pessoa, ou com ?parado=1 no endereço (capturas e testes, como o ?still=1
// das maquetes). Parado, tudo aparece inteiro e completo: o fio desenhado, o nome em foco, o céu sem andar.
import { useSyncExternalStore } from 'react'

const CONSULTA = '(prefers-reduced-motion: reduce)'

/** Marca o documento como parado quando o endereço pede. Chamado uma vez, antes de desenhar. */
export function marcarParadoPeloEndereco(): void {
  if (typeof document === 'undefined') return
  const pedido = new URLSearchParams(location.search)
  if (pedido.has('parado') || pedido.has('still')) document.documentElement.classList.add('parado')
}

export function menosMovimentoAgora(): boolean {
  if (typeof document === 'undefined') return true
  if (document.documentElement.classList.contains('parado')) return true
  return typeof matchMedia !== 'undefined' && matchMedia(CONSULTA).matches
}

function assinar(avisar: () => void): () => void {
  if (typeof matchMedia === 'undefined') return () => undefined
  const lista = matchMedia(CONSULTA)
  lista.addEventListener('change', avisar)
  return () => lista.removeEventListener('change', avisar)
}

export function useMenosMovimento(): boolean {
  return useSyncExternalStore(assinar, menosMovimentoAgora, () => true)
}
