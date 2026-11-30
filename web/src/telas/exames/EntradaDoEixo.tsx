import { useEffect, useLayoutEffect, useState } from 'react'
import { caminhoDoEixo } from '../../dominio/curva/grafico.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { FioEntrada, PONTA_DA_PIPA, useCenaDoFio } from '../../ui/index.ts'

export interface PropsDaEntradaDoEixo {
  /** O elemento em cujo alto o eixo do tempo começa. */
  eixo: HTMLElement | null
  /** Onde o fio corre, contado do alto do `eixo` (lista: 38 no computador, 34 no telefone; gráfico: o ye). */
  alturaDoFio: number
  /** Até onde o eixo vai (o fim do tempo), no x do `eixo`: o svg começa na borda do quadro. */
  xDoFim: number
  /** Ponto aceso pendurado no trecho que desce (o aviso do laudo aguardando): o elemento e a altura do ponto nele. */
  pausa?: { elemento: HTMLElement | null; py: number } | null
}

interface Desenho {
  d: string
  fundo: number
  largura: number
  altura: number
}

/**
 * Em Exames o fio que sai da pipa não termina numa lista: desce pela margem, dobra e vira o eixo do tempo
 * (maquetes/40-exames.html). A tela mede onde o eixo caiu, desenha a entrada com a peça FioEntrada e pede à cena
 * que meça de novo, para a ponta descer junto com o resto. As listas desta tela não recebem a entrada.
 */
export function EntradaDoEixo({ eixo, alturaDoFio, xDoFim, pausa }: PropsDaEntradaDoEixo) {
  const cena = useCenaDoFio()
  const raio = useArranjo() === 'telefone' ? 16 : 24
  const [desenho, setDesenho] = useState<Desenho | null>(null)
  const elementoDaPausa = pausa?.elemento ?? null
  const pyDaPausa = pausa?.py ?? 0

  useLayoutEffect(() => {
    if (!eixo) return
    const medir = () => {
      // O topo é o primeiro da cena: o canto dele é o canto da cena, de onde a FioEntrada conta.
      const topo = eixo.ownerDocument.querySelector<HTMLElement>('[data-topo]')
      const pipa = Array.from(eixo.ownerDocument.querySelectorAll<HTMLElement>('[data-ponta-do-fio]')).find(
        (p) => p.getBoundingClientRect().width > 0,
      )
      if (!topo || !pipa) return
      const base = topo.getBoundingClientRect()
      const p = pipa.getBoundingClientRect()
      const ponta = { x: p.left - base.left + p.width * PONTA_DA_PIPA.x, y: p.top - base.top + p.height * PONTA_DA_PIPA.y }
      const caixaDoEixo = eixo.getBoundingClientRect()
      const yDoEixo = caixaDoEixo.top - base.top + alturaDoFio
      // O fim do tempo vem contado do quadro (o svg começa na borda dele); o desenho conta da borda da janela.
      const fimNoTopo = xDoFim + caixaDoEixo.left - base.left
      const vaos = elementoDaPausa ? [elementoDaPausa.getBoundingClientRect().top - base.top + pyDaPausa] : []
      const novo: Desenho = {
        d: caminhoDoEixo(ponta, yDoEixo, fimNoTopo, raio, vaos),
        fundo: base.height,
        largura: Math.ceil(base.width),
        altura: Math.ceil(yDoEixo + 4),
      }
      setDesenho((antes) =>
        antes && antes.d === novo.d && antes.largura === novo.largura && antes.fundo === novo.fundo ? antes : novo,
      )
    }
    medir()
    // O que muda o lugar do eixo muda a altura da página (aviso que chega, letra que carrega) ou a largura.
    const observador = new ResizeObserver(medir)
    observador.observe(eixo.ownerDocument.body)
    return () => observador.disconnect()
  }, [eixo, alturaDoFio, xDoFim, raio, elementoDaPausa, pyDaPausa])

  const d = desenho?.d
  useEffect(() => {
    if (d) cena?.pedirMedida()
  }, [cena, d])

  if (!desenho) return null
  return <FioEntrada d={desenho.d} fundo={desenho.fundo} largura={desenho.largura} altura={desenho.altura} />
}
