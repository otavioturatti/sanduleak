import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  type HTMLAttributes,
  type ReactNode,
} from 'react'
import { menosMovimentoAgora } from '../../estilo/movimento.ts'
import { PONTA_DA_PIPA } from '../Marca.tsx'
import { caminhoDaEntrada, desenhadoAte, planejarDesenho, type PlanoDoDesenho } from './desenho.ts'
import css from './fio.module.css'
import { FioEntrada } from './FioEntrada.tsx'

interface ContextoDaCena {
  /** Uma lista do fio mudou: mede de novo, e a ponta continua dali (ou desce do começo, se ainda não desceu). */
  pedirMedida: () => void
  /** Ao confirmar: o fio puxa a pipa, uma vez. */
  puxarAPipa: () => void
}

const Contexto = createContext<ContextoDaCena | null>(null)

export function useCenaDoFio(): ContextoDaCena | null {
  return useContext(Contexto)
}

/** O fecho da tarefa: o ponto do fim fecha e a pipa do topo sobe 6 px e volta. Sem cena, não faz nada. */
export function usePuxarAPipa(): () => void {
  const cena = useContext(Contexto)
  return cena?.puxarAPipa ?? semEfeito
}
function semEfeito(): void {}

export interface PropsDaCenaDoFio extends HTMLAttributes<HTMLDivElement> {
  /** Quando muda (a rota), o fio volta a descer do começo. */
  chave?: string
  /** Segundos antes de a ponta sair. No topo grande, o nome entra em foco primeiro (0,9 s). */
  atraso?: number
  /** Desenha o fio de entrada, da pipa marcada com `pontaDoFio` até a primeira lista que o recebe. */
  entrada?: boolean
  children?: ReactNode
}

interface Medida {
  plano: PlanoDoDesenho
  comprimentos: number[]
  /** performance.now() de quando o plano começou. */
  desde: number
}

function px(no: Element, pseudo: '::before' | '::after'): number {
  const altura = parseFloat(getComputedStyle(no, pseudo).height)
  return Number.isFinite(altura) && altura > 0 ? altura : 0
}

function comprimentoDe(caminho: SVGPathElement | undefined): number {
  if (!caminho?.getAttribute('d')) return 0
  try {
    return caminho.getTotalLength()
  } catch {
    return 0
  }
}

function segundos(n: number): string {
  return `${n.toFixed(3)}s`
}

/**
 * A cena do fio: a região da tela onde o fio desce (a moldura da criança, uma tela de céu inteiro).
 * Mede cada trecho depois que as letras carregam e de novo quando uma lista muda, e dá a cada um o instante e a
 * duração, para a ponta descer de uma vez só (o que maquetes/fio.js fazia). Com menos movimento, tudo aparece
 * inteiro e parado.
 */
export function CenaDoFio({ chave, atraso = 0.3, entrada = true, className, children, ...resto }: PropsDaCenaDoFio) {
  const raiz = useRef<HTMLDivElement | null>(null)
  const medida = useRef<Medida | null>(null)
  const agendado = useRef(0)
  const letrasProntas = useRef(false)
  const fecho = useRef(0)

  const desenharEntrada = useCallback(() => {
    const no = raiz.current
    const svg = no?.querySelector<SVGSVGElement>('svg[data-fio-entrada="auto"]')
    if (!no || !svg) return 0
    const caminhos = svg.querySelectorAll<SVGPathElement>('path')
    const [retEscuro, retClaro] = Array.from(svg.querySelectorAll<SVGRectElement>('rect'))
    // A pipa que está na tela (uma peça pode trazer outra, escondida no arranjo de agora).
    const pipa = Array.from(no.querySelectorAll<HTMLElement>('[data-ponta-do-fio]')).find((p) => p.getBoundingClientRect().width > 0)
    const alvo = no.querySelector<HTMLElement>('[data-fio-alvo]')
    const topo = pipa?.closest<HTMLElement>('[data-topo]') ?? no.querySelector<HTMLElement>('[data-topo]')
    // Topo encolhido (fixo no alto): a pipa saiu do lugar; o fio de entrada fica onde estava.
    if (topo?.dataset.rolado === 'true') return comprimentoDe(caminhos[0])
    const caixa = no.getBoundingClientRect()
    const largura = Math.ceil(caixa.width)
    let d = ''
    let fundo = 0
    // O desenho vai só até onde o fio chega (o alto da lista). Medir pela altura da cena prendia a página: o próprio
    // desenho entra na altura que ele mede, e a página nunca mais encolhia (sobrava tela vazia depois do conteúdo).
    let altura = 0
    if (pipa && alvo) {
      const p = pipa.getBoundingClientRect()
      const a = alvo.getBoundingClientRect()
      const x = parseFloat(getComputedStyle(alvo).getPropertyValue('--fio-x')) || 0
      const ponta = { x: p.left - caixa.left + p.width * PONTA_DA_PIPA.x, y: p.top - caixa.top + p.height * PONTA_DA_PIPA.y }
      const destino = { x: a.left - caixa.left + x, y: a.top - caixa.top }
      d = caminhoDaEntrada(ponta, destino)
      altura = d ? Math.ceil(destino.y + 2) : 0
      if (topo) fundo = Math.min(altura, topo.getBoundingClientRect().bottom - caixa.top)
      else fundo = alvo.closest('.escuro') ? altura : 0
    }
    svg.setAttribute('width', String(largura))
    svg.setAttribute('height', String(altura))
    svg.setAttribute('viewBox', `0 0 ${largura} ${Math.max(altura, 1)}`)
    retEscuro?.setAttribute('width', String(largura))
    retEscuro?.setAttribute('height', String(Math.max(0, fundo)))
    retClaro?.setAttribute('width', String(largura))
    retClaro?.setAttribute('y', String(Math.max(0, fundo)))
    retClaro?.setAttribute('height', String(Math.max(0, altura - fundo)))
    caminhos.forEach((caminho) => caminho.setAttribute('d', d))
    return d ? comprimentoDe(caminhos[0]) : 0
  }, [])

  const medir = useCallback(
    (animar: boolean) => {
      const no = raiz.current
      if (!no) return
      if (entrada) desenharEntrada()
      const itens = Array.from(no.querySelectorAll<HTMLElement>('[data-fio-item]'))
      // A entrada automática e a que uma tela desenha (Exames) descem juntas, antes da lista.
      const desenhos = Array.from(no.querySelectorAll<SVGSVGElement>('svg[data-fio-entrada]'))
      const caminhos = desenhos.flatMap((svg) => Array.from(svg.querySelectorAll<SVGPathElement>('path')))
      let comprimentoDaEntrada = 0
      for (const svg of desenhos) {
        const comprimento = comprimentoDe(svg.querySelector<SVGPathElement>('path') ?? undefined)
        comprimentoDaEntrada = Math.max(comprimentoDaEntrada, comprimento)
        svg.querySelectorAll<SVGPathElement>('path').forEach((c) => c.style.setProperty('--comprimento', String(Math.ceil(comprimento + 1))))
      }

      // Menos movimento, ou a volta a uma tela já aberta nesta sessão (a moldura marca `data-entrada="direta"` na
      // raiz da casa, moldura/entradaDaTela.ts): o fio aparece inteiro, sem descer de novo.
      if (menosMovimentoAgora() || no.dataset['entrada'] === 'direta') {
        no.classList.remove('fio-espera', 'fio-ok')
        no.classList.add('fio-inteiro')
        return
      }
      // Só o tamanho mudou: o caminho da entrada já foi refeito; as linhas dos itens são do CSS e seguem certas.
      if (!animar) return

      const comprimentos = [comprimentoDaEntrada]
      for (const item of itens) comprimentos.push(px(item, '::before'), px(item, '::after'))

      const agora = performance.now()
      const anterior = medida.current
      const jaDesenhado = anterior
        ? desenhadoAte(anterior.plano, anterior.comprimentos, (agora - anterior.desde) / 1000)
        : 0
      const tempo = parseFloat(getComputedStyle(no).getPropertyValue('--fio-tempo')) || 1.8
      const plano = planejarDesenho(comprimentos, tempo, atraso, jaDesenhado)
      medida.current = { plano, comprimentos, desde: agora }

      const [daEntrada, ...dosItens] = plano.trechos
      caminhos.forEach((c) => {
        c.style.setProperty('--d0', segundos(daEntrada?.inicio ?? 0))
        c.style.setProperty('--t0', segundos(daEntrada?.duracao ?? 0))
      })
      itens.forEach((item, i) => {
        const antes = dosItens[i * 2]
        const depois = dosItens[i * 2 + 1]
        item.style.setProperty('--d1', segundos(antes?.inicio ?? 0))
        item.style.setProperty('--t1', segundos(antes?.duracao ?? 0))
        item.style.setProperty('--d2', segundos(depois?.inicio ?? 0))
        item.style.setProperty('--t2', segundos(depois?.duracao ?? 0))
        item.style.setProperty('--chega', segundos(antes?.chega ?? 0))
      })
      no.style.setProperty('--fio-fim', segundos(plano.fim))
      // Recomeça as animações com os tempos novos: tirar a classe, deixar o navegador ver, pôr de volta.
      no.classList.remove('fio-ok', 'fio-inteiro')
      void no.offsetWidth
      no.classList.remove('fio-espera')
      no.classList.add('fio-ok')
    },
    [atraso, desenharEntrada, entrada],
  )

  const pedirMedida = useCallback(() => {
    if (!letrasProntas.current || agendado.current) return
    agendado.current = requestAnimationFrame(() => {
      agendado.current = 0
      medir(true)
    })
  }, [medir])

  // A primeira medida espera as letras: com a letra de reserva, as alturas e o caminho sairiam errados.
  useLayoutEffect(() => {
    let vivo = true
    medida.current = null
    letrasProntas.current = false
    const no = raiz.current
    if (no && !menosMovimentoAgora()) {
      no.classList.remove('fio-ok', 'fio-inteiro')
      no.classList.add('fio-espera')
    }
    const comecar = () => {
      if (!vivo) return
      letrasProntas.current = true
      agendado.current = requestAnimationFrame(() => {
        agendado.current = 0
        medir(true)
      })
    }
    const letras = typeof document !== 'undefined' ? document.fonts : undefined
    if (letras?.ready) letras.ready.then(comecar, comecar)
    else comecar()
    return () => {
      vivo = false
      if (agendado.current) cancelAnimationFrame(agendado.current)
      agendado.current = 0
    }
  }, [chave, medir])

  // Mudou o tamanho (janela, letra maior): refaz o caminho da entrada sem animar de novo.
  useEffect(() => {
    const no = raiz.current
    if (!no || typeof ResizeObserver === 'undefined') return
    let primeira = true
    let quadro = 0
    const observador = new ResizeObserver(() => {
      if (primeira) {
        primeira = false
        return
      }
      if (!letrasProntas.current) return
      cancelAnimationFrame(quadro)
      quadro = requestAnimationFrame(() => medir(false))
    })
    observador.observe(no)
    return () => {
      observador.disconnect()
      cancelAnimationFrame(quadro)
    }
  }, [medir])

  const puxarAPipa = useCallback(() => {
    const no = raiz.current
    if (!no || menosMovimentoAgora()) return
    no.classList.remove('fecho')
    void no.offsetWidth
    no.classList.add('fecho')
    window.clearTimeout(fecho.current)
    fecho.current = window.setTimeout(() => no.classList.remove('fecho'), 1200)
  }, [])

  useEffect(() => () => window.clearTimeout(fecho.current), [])

  const valor = useMemo(() => ({ pedirMedida, puxarAPipa }), [pedirMedida, puxarAPipa])

  return (
    <Contexto.Provider value={valor}>
      <div ref={raiz} className={[css.cena, className].filter(Boolean).join(' ')} {...resto}>
        {children}
        {entrada ? <FioEntrada /> : null}
      </div>
    </Contexto.Provider>
  )
}
