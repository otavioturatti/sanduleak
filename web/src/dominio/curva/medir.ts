import { useLayoutEffect, useState } from 'react'

/**
 * Largura real do elemento, para o gráfico ser desenhado no tamanho em que aparece.
 * Devolve uma função para pôr em `ref`: assim a medida começa quando o elemento
 * aparece, mesmo que ele só entre na tela depois de os dados chegarem.
 */
export function useLargura<T extends HTMLElement>(): [(elemento: T | null) => void, number] {
  const [elemento, setElemento] = useState<T | null>(null)
  const [largura, setLargura] = useState(0)

  useLayoutEffect(() => {
    if (!elemento) return
    setLargura(elemento.clientWidth)
    const observador = new ResizeObserver(([entrada]) => {
      if (entrada) setLargura(Math.round(entrada.contentRect.width))
    })
    observador.observe(elemento)
    return () => observador.disconnect()
  }, [elemento])

  return [setElemento, largura]
}
