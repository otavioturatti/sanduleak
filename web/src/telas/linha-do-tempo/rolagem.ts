// O que a linha do tempo precisa saber da rolagem: se o topo grande já encolheu (a barra de anos aparece), qual ano
// está na tela, onde a coluna da direita fica presa e levar o foco até o registro ou o ano do endereço (#...).
import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { useLocation } from 'react-router'

/** Altura do topo encolhido mais a barra de anos: o que fica preso no alto da tela no computador. */
const PRESO_NO_ALTO = 108 + 60
/** O topo encolhido, no computador. */
const TOPO_ENCOLHIDO = 108
/** O respiro do pé da página (moldura.module.css): a coluna presa acaba nele, como a página. */
const RESPIRO_DO_PE = 32

/**
 * A coluna ao lado da lista acompanha a página, sem caixa de rolagem própria (uma barra de rolagem por tela): o `top`
 * do position: sticky dela. Quando cabe na janela, fica presa embaixo do topo encolhido; mais alta que a janela, rola
 * com a página e para quando o pé dela aparece (o top fica negativo). Mede de novo quando a coluna ou a janela mudam.
 */
export function useColunaPresa(coluna: RefObject<HTMLElement | null>, ligado: boolean): number | undefined {
  const [alto, setAlto] = useState<number | undefined>(undefined)
  useLayoutEffect(() => {
    const no = coluna.current
    if (!ligado || !no) return
    const medir = () => setAlto(Math.min(TOPO_ENCOLHIDO, Math.round(window.innerHeight - no.offsetHeight - RESPIRO_DO_PE)))
    medir()
    window.addEventListener('resize', medir)
    const observador = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(medir)
    observador?.observe(no)
    return () => {
      window.removeEventListener('resize', medir)
      observador?.disconnect()
    }
  }, [coluna, ligado])
  return ligado ? alto : undefined
}

/**
 * O topo grande saiu da tela e virou o curto (o mesmo momento em que a moldura encolhe o topo): uma marca de 1 px
 * no alto da tela da linha, logo embaixo do topo grande, sai da tela por cima.
 */
export function useTopoEncolhido(): [RefObject<HTMLDivElement | null>, boolean] {
  const marca = useRef<HTMLDivElement | null>(null)
  const [encolhido, setEncolhido] = useState(false)
  useEffect(() => {
    const no = marca.current
    if (!no || typeof IntersectionObserver === 'undefined') return
    const observador = new IntersectionObserver(([entrada]) => {
      if (entrada) setEncolhido(!entrada.isIntersecting && entrada.boundingClientRect.top < 0)
    })
    observador.observe(no)
    return () => observador.disconnect()
  }, [])
  return [marca, encolhido]
}

/** O ano que está no alto da lista agora: o último separador que já passou por baixo da barra de anos. */
export function useAnoNaTela(ligado: boolean, primeiro: string | undefined): string | undefined {
  const [atual, setAtual] = useState<string | undefined>(primeiro)
  useEffect(() => {
    if (!ligado) return
    let pedido = 0
    const medir = () => {
      pedido = 0
      let ano = primeiro
      for (const no of document.querySelectorAll<HTMLElement>('[data-ano]')) {
        if (no.getBoundingClientRect().top <= PRESO_NO_ALTO + 16) ano = no.dataset.ano
      }
      setAtual(ano)
    }
    const aoRolar = () => {
      if (pedido === 0) pedido = requestAnimationFrame(medir)
    }
    medir()
    window.addEventListener('scroll', aoRolar, { passive: true })
    return () => {
      window.removeEventListener('scroll', aoRolar)
      if (pedido !== 0) cancelAnimationFrame(pedido)
    }
  }, [ligado, primeiro])
  return atual
}

/**
 * Quem segue um link para dentro da lista (a linha do que espera, o aviso do topo encolhido, a barra de anos)
 * chega com o foco no lugar: o item do endereço (#reg-..., #ano-..., #espera) recebe o foco, para o teclado e o
 * leitor de tela continuarem dali. `pronto`: a lista já chegou.
 */
export function useFocoNoEndereco(pronto: boolean): void {
  const { hash, key } = useLocation()
  useEffect(() => {
    if (!pronto || hash.length < 2) return
    const alvo = document.getElementById(decodeURIComponent(hash.slice(1)))
    if (!alvo) return
    alvo.scrollIntoView({ block: 'start' })
    alvo.focus({ preventScroll: true })
  }, [pronto, hash, key])
}
