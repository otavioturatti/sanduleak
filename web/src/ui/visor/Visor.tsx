import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from 'react'
import { useArranjo } from '../../estilo/arranjo.ts'
import { Botao } from '../Botao.tsx'
import {
  andar,
  LARGURA_DE_LEITURA,
  limitar,
  limitesDaLargura,
  mudarTamanho,
  naLarguraDaJanela,
  PASSO_DE_ZOOM,
  PROPORCAO_A4,
  vistaInicial,
  type Tamanho,
  type Vista,
} from './conta.ts'
import css from './visor.module.css'

/** A posição de cada papel, lembrada de um item para o outro e ao voltar à tela (só na memória da aba). */
const POSICOES = new Map<string, Vista>()

export interface PropsDoVisor {
  /** Imagem da página da vez. Nula enquanto chega: a janela fica no lugar, vazia. */
  src: string | null
  /** O que a página é, para o leitor de tela ("Laudo do Laboratório Quelvara, página 1, como foi enviado"). */
  alt: string
  pagina: number
  totalDePaginas: number
  aoTrocarPagina?: (pagina: number) => void
  /** Chave da posição lembrada (o documento). A posição de cada página fica guardada com ela. */
  chave?: string
  /** Texto curto ao lado do número da página ("Arraste o papel para ver o resto."), só no computador. */
  dica?: ReactNode
  /** Quando a imagem não veio: o que houve, em texto, no lugar do papel. */
  falha?: ReactNode
  /** Na tela cheia do telefone, embaixo do papel: o campo da vez, para conferir sem sair do papel. */
  rodapeDaTelaCheia?: ReactNode
  className?: string
}

/**
 * O papel do laudo. No computador abre com a página inteira na largura da janela, do alto (todas as colunas do laudo
 * à vista); no telefone, em tamanho de leitura, no alto à esquerda. A pessoa arrasta (mouse e dedo), rola, faz pinça,
 * usa as setas, "Mais perto", "Mais longe", "Página inteira" (no computador, que volta ao jeito como abre) ou "Tela
 * cheia" (no telefone).
 */
export function Visor({
  src,
  alt,
  pagina,
  totalDePaginas,
  aoTrocarPagina,
  chave,
  dica,
  falha,
  rodapeDaTelaCheia,
  className,
}: PropsDoVisor) {
  const arranjo = useArranjo()
  const leitura = LARGURA_DE_LEITURA[arranjo]
  const janelaRef = useRef<HTMLDivElement | null>(null)
  const [janela, setJanela] = useState<Tamanho>({ largura: 0, altura: 0 })
  const [proporcao, setProporcao] = useState(PROPORCAO_A4)
  const chaveDaPosicao = `${chave ?? 'papel'}:${pagina}:${arranjo}`
  // Nula: o papel como abre (no computador, na largura da janela, do alto), acompanhando a janela até a pessoa mexer.
  const [guardada, setGuardada] = useState<Vista | null>(() => POSICOES.get(chaveDaPosicao) ?? null)
  const [cheia, setCheia] = useState(false)
  const [arrastando, setArrastando] = useState(false)
  const ponteiros = useRef(new Map<number, { x: number; y: number }>())
  const janelaAntes = useRef<Tamanho>(janela)
  const idDaSituacao = useId()

  const inicial = useCallback(() => vistaInicial(janela, proporcao, leitura, arranjo), [janela, proporcao, leitura, arranjo])
  const vista = guardada ?? inicial()
  const vistaAtual = useRef(vista)
  vistaAtual.current = vista
  /** Toda mudança da pessoa parte do que está na tela. */
  const mexer = useCallback((mudar: (v: Vista) => Vista) => setGuardada((v) => mudar(v ?? inicial())), [inicial])

  // A janela muda de tamanho com a tela (e ao abrir a tela cheia).
  useLayoutEffect(() => {
    const no = janelaRef.current
    if (!no) return
    const medir = () => setJanela({ largura: no.clientWidth, altura: no.clientHeight })
    medir()
    if (typeof ResizeObserver === 'undefined') return
    const observador = new ResizeObserver(medir)
    observador.observe(no)
    return () => observador.disconnect()
  }, [cheia])

  // Página nova (ou outro documento): volta à posição lembrada dela, ou ao jeito como o papel abre.
  useLayoutEffect(() => {
    setGuardada(POSICOES.get(chaveDaPosicao) ?? null)
  }, [chaveDaPosicao])

  useLayoutEffect(() => {
    const antes = janelaAntes.current
    janelaAntes.current = janela
    setGuardada((v) => {
      if (!v) return v
      // Na largura da janela, o papel acompanha a janela que muda de tamanho, no mesmo ponto da página.
      if (arranjo === 'computador' && naLarguraDaJanela(v, antes) && janela.largura > 0 && janela.largura !== antes.largura) {
        return limitar({ largura: janela.largura, x: 0, y: v.y * (janela.largura / v.largura) }, janela, proporcao)
      }
      return limitar(v, janela, proporcao)
    })
  }, [janela, proporcao, arranjo])

  useEffect(() => {
    if (guardada) POSICOES.set(chaveDaPosicao, guardada)
    else POSICOES.delete(chaveDaPosicao)
  }, [chaveDaPosicao, guardada])

  const limites = limitesDaLargura(janela, proporcao, leitura)
  const meio = { x: janela.largura / 2, y: janela.altura / 2 }
  const naLargura = naLarguraDaJanela(vista, janela)

  const zoom = useCallback(
    (fator: number, centro: { x: number; y: number }) => {
      mexer((v) => mudarTamanho(v, v.largura * fator, centro, janela, proporcao, limitesDaLargura(janela, proporcao, leitura)))
    },
    [mexer, janela, proporcao, leitura],
  )

  // Rolar move o papel; com Ctrl (a pinça do touchpad) muda o tamanho. No fim do papel, a página rola normal.
  useEffect(() => {
    const no = janelaRef.current
    if (!no) return
    const aoRolar = (evento: WheelEvent) => {
      const caixa = no.getBoundingClientRect()
      if (evento.ctrlKey) {
        evento.preventDefault()
        zoom(Math.exp(-evento.deltaY / 300), { x: evento.clientX - caixa.left, y: evento.clientY - caixa.top })
        return
      }
      // No fim do papel a página (ou a coluna) rola normal: só segura a rolagem quando o papel anda.
      const v = vistaAtual.current
      const nova = andar(v, -evento.deltaX, -evento.deltaY, janela, proporcao)
      if (nova.x === v.x && nova.y === v.y) return
      evento.preventDefault()
      setGuardada(nova)
    }
    no.addEventListener('wheel', aoRolar, { passive: false })
    return () => no.removeEventListener('wheel', aoRolar)
  }, [zoom, janela, proporcao])

  const aoApertar = (evento: PointerEvent<HTMLDivElement>) => {
    if (evento.button !== 0 && evento.pointerType === 'mouse') return
    evento.currentTarget.setPointerCapture(evento.pointerId)
    ponteiros.current.set(evento.pointerId, { x: evento.clientX, y: evento.clientY })
    setArrastando(true)
  }

  const aoMover = (evento: PointerEvent<HTMLDivElement>) => {
    const antes = ponteiros.current.get(evento.pointerId)
    if (!antes) return
    const agora = { x: evento.clientX, y: evento.clientY }
    if (ponteiros.current.size >= 2) {
      // Pinça: a distância entre os dois dedos muda o tamanho, em volta do meio deles.
      const [a, b] = Array.from(ponteiros.current.entries())
      if (!a || !b) return
      const outro = a[0] === evento.pointerId ? b[1] : a[1]
      const distanciaAntes = Math.hypot(antes.x - outro.x, antes.y - outro.y)
      const distanciaAgora = Math.hypot(agora.x - outro.x, agora.y - outro.y)
      const caixa = evento.currentTarget.getBoundingClientRect()
      if (distanciaAntes > 0) {
        zoom(distanciaAgora / distanciaAntes, { x: (agora.x + outro.x) / 2 - caixa.left, y: (agora.y + outro.y) / 2 - caixa.top })
      }
    } else {
      mexer((v) => andar(v, agora.x - antes.x, agora.y - antes.y, janela, proporcao))
    }
    ponteiros.current.set(evento.pointerId, agora)
  }

  const aoSoltar = (evento: PointerEvent<HTMLDivElement>) => {
    ponteiros.current.delete(evento.pointerId)
    if (ponteiros.current.size === 0) setArrastando(false)
  }

  const aoTeclar = (evento: KeyboardEvent<HTMLDivElement>) => {
    const passo = evento.shiftKey ? 160 : 48
    const movimentos: Record<string, [number, number]> = {
      ArrowLeft: [passo, 0],
      ArrowRight: [-passo, 0],
      ArrowUp: [0, passo],
      ArrowDown: [0, -passo],
      PageUp: [0, janela.altura * 0.8],
      PageDown: [0, -janela.altura * 0.8],
    }
    const movimento = movimentos[evento.key]
    if (movimento) {
      evento.preventDefault()
      mexer((v) => andar(v, movimento[0], movimento[1], janela, proporcao))
    } else if (evento.key === '+' || evento.key === '=') {
      evento.preventDefault()
      zoom(PASSO_DE_ZOOM, meio)
    } else if (evento.key === '-') {
      evento.preventDefault()
      zoom(1 / PASSO_DE_ZOOM, meio)
    } else if (evento.key === 'Home') {
      evento.preventDefault()
      setGuardada(null)
    } else if (evento.key === 'Escape' && cheia) {
      setCheia(false)
    }
  }

  const situacao = `Página ${pagina} de ${totalDePaginas}`
  const telefone = arranjo === 'telefone'
  const trocaDePagina = aoTrocarPagina !== undefined && totalDePaginas > 1
  // Até o tamanho de leitura, o passo é chegar perto; maior que ele, voltar.
  const maisPerto = vista.largura <= leitura + 0.5

  const conteudo = (
    <div className={[css.visor, className].filter(Boolean).join(' ')}>
      <div
        ref={janelaRef}
        className={[css.janela, arrastando ? css.arrastando : null].filter(Boolean).join(' ')}
        tabIndex={0}
        role="group"
        aria-roledescription="visor do papel"
        aria-label={`${alt}. ${situacao}. Use as setas para mover o papel e mais ou menos para mudar o tamanho.`}
        onPointerDown={aoApertar}
        onPointerMove={aoMover}
        onPointerUp={aoSoltar}
        onPointerCancel={aoSoltar}
        onKeyDown={aoTeclar}
      >
        {src ? (
          <img
            className={css.pagina}
            src={src}
            alt={alt}
            draggable={false}
            onLoad={(evento) => {
              const imagem = evento.currentTarget
              if (imagem.naturalWidth > 0) setProporcao(imagem.naturalHeight / imagem.naturalWidth)
            }}
            style={{ width: vista.largura, transform: `translate(${vista.x}px, ${vista.y}px)` }}
          />
        ) : (
          <p className={css.vazio}>{falha ?? 'Buscando a página'}</p>
        )}
      </div>
      <div className={css.barra}>
        <span className={css.situacao} id={idDaSituacao} aria-live="polite">
          {situacao}
          {dica && !telefone ? <>. {dica}</> : null}
        </span>
        {aoTrocarPagina && pagina > 1 ? (
          <Botao variante="neutro" compacto onClick={() => aoTrocarPagina(pagina - 1)}>
            Página {pagina - 1}
          </Botao>
        ) : null}
        {aoTrocarPagina && pagina < totalDePaginas ? (
          <Botao variante="neutro" compacto onClick={() => aoTrocarPagina(pagina + 1)}>
            Página {pagina + 1}
          </Botao>
        ) : null}
        {telefone && !cheia ? (
          // No telefone cabe um botão de tamanho, que alterna: "Mais perto" no tamanho de leitura, "Mais longe"
          // depois de chegar perto. Com a troca de página na barra, ele fica só na tela cheia (e na pinça), para a
          // barra caber numa linha.
          trocaDePagina ? null : maisPerto ? (
            <Botao variante="neutro" compacto onClick={() => zoom(PASSO_DE_ZOOM, meio)} disabled={vista.largura >= limites.max - 0.5}>
              Mais perto
            </Botao>
          ) : (
            <Botao variante="neutro" compacto onClick={() => zoom(1 / PASSO_DE_ZOOM, meio)}>
              Mais longe
            </Botao>
          )
        ) : (
          <>
            <Botao variante="neutro" compacto onClick={() => zoom(1 / PASSO_DE_ZOOM, meio)} disabled={vista.largura <= limites.min + 0.5}>
              Mais longe
            </Botao>
            <Botao variante="neutro" compacto onClick={() => zoom(PASSO_DE_ZOOM, meio)} disabled={vista.largura >= limites.max - 0.5}>
              Mais perto
            </Botao>
          </>
        )}
        {telefone ? (
          cheia ? null : (
            <Botao variante="neutro" compacto onClick={() => setCheia(true)}>
              Tela cheia
            </Botao>
          )
        ) : (
          // Volta ao jeito como o papel abre: a página na largura da janela, do alto. Já nele, não é uma ação.
          <Botao variante="neutro" compacto onClick={() => setGuardada(null)} disabled={naLargura}>
            Página inteira
          </Botao>
        )}
      </div>
    </div>
  )

  if (!cheia) return conteudo
  return (
    <div className={css.cheia} role="dialog" aria-modal="true" aria-label={alt}>
      <div className={css.cheiaTopo}>
        <span className={css.situacao}>{situacao}</span>
        <Botao variante="neutro" compacto onClick={() => setCheia(false)}>
          Voltar
        </Botao>
      </div>
      {conteudo}
      {rodapeDaTelaCheia ? <div className={css.cheiaRodape}>{rodapeDaTelaCheia}</div> : null}
    </div>
  )
}
