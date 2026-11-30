// A entrada da conta de escola fecha por falta de uso (maquetes/50-escola.html, quadro inativa-c). O computador da
// escola é de uso comum: quem sentar depois não pode encontrar uma criança aberta, nem o texto que ficou no campo. O
// back de hoje mantém a sessão por 30 dias sem olhar o uso; enquanto o pedido ao Kristen não chega, o relógio é do
// front: um tempo fixo sem toque nem tecla, com um minuto de aviso antes de sair de verdade.
//
// O relógio vale em toda tela da conta de escola (a Guarda o monta) e conta o uso de todas as abas do navegador: a
// professora que escreve na aba 2 não perde a entrada porque a aba 1 ficou parada (sessao/entreAbas.ts).
import { useCallback, useEffect, useRef, useState } from 'react'
import { ouvirUsoDeOutraAba, UsoEntreAbas, type ArmazenamentoDoUso } from '../sessao/entreAbas.ts'

/** Sem toque nem tecla em nenhuma aba por este tempo, a entrada fecha. */
export const TEMPO_SEM_USO_ATE_FECHAR_MS = 10 * 60_000
/** Quanto antes de fechar a tela avisa ("a entrada fecha sozinha em 1 minuto"). */
export const AVISO_ANTES_DE_FECHAR_MS = 60_000

/** O que conta como uso: tocar, clicar ou apertar uma tecla. Mexer o mouse não conta (ninguém precisa estar ali). */
export const EVENTOS_DE_USO = ['pointerdown', 'keydown'] as const

export type FaseDoUso = 'em_uso' | 'avisando' | 'fechar'

export function faseDoUso(semUsoHaMs: number): FaseDoUso {
  if (semUsoHaMs >= TEMPO_SEM_USO_ATE_FECHAR_MS) return 'fechar'
  if (semUsoHaMs >= TEMPO_SEM_USO_ATE_FECHAR_MS - AVISO_ANTES_DE_FECHAR_MS) return 'avisando'
  return 'em_uso'
}

/** Quanto falta para a próxima fase. Nulo: já é hora de fechar. */
export function msAteAProximaFase(semUsoHaMs: number): number | null {
  const avisar = TEMPO_SEM_USO_ATE_FECHAR_MS - AVISO_ANTES_DE_FECHAR_MS
  if (semUsoHaMs < avisar) return avisar - semUsoHaMs
  if (semUsoHaMs < TEMPO_SEM_USO_ATE_FECHAR_MS) return TEMPO_SEM_USO_ATE_FECHAR_MS - semUsoHaMs
  return null
}

/**
 * A fase desta aba depois de olhar o relógio. Fechar não volta atrás: a saída já começou. Enquanto avisa, só o
 * "Continuar aqui" (desta aba ou de outra) volta o relógio, e ele chega como um uso mais recente.
 */
export function proximaFase(antes: FaseDoUso, semUsoHaMs: number): FaseDoUso {
  if (antes === 'fechar') return 'fechar'
  return faseDoUso(semUsoHaMs)
}

/** O que o relógio usa do navegador. Os testes trocam por um relógio e um armazenamento falsos. */
export interface AmbienteDoRelogio {
  /** Onde chegam os toques e as teclas desta aba (padrão: a janela). */
  alvo?: EventTarget
  armazenamento?: ArmazenamentoDoUso
  agora?: () => number
  /** Avisa quando outra aba gravou um uso (padrão: o evento `storage` da janela). */
  ouvirOutras?: (aoMudar: () => void) => () => void
}

/**
 * O relógio de uso. Enquanto avisa, só "Continuar aqui" volta o relógio: uma tecla qualquer no aviso não pode bastar,
 * porque o aviso existe para alguém dizer que ainda está ali (por isso Esc também não fecha o aviso).
 * O tempo é lido do relógio da máquina a cada passo, e não contado: aba em segundo plano atrasa os temporizadores,
 * e ao voltar a página tem de saber que o tempo já passou.
 */
export function useRelogioDeUso(ligado: boolean, ambiente: AmbienteDoRelogio = {}): { fase: FaseDoUso; continuar: () => void } {
  const [fase, setFase] = useState<FaseDoUso>('em_uso')
  const doAmbiente = useRef(ambiente)
  doAmbiente.current = ambiente
  const continuarAgora = useRef<() => void>(() => undefined)

  useEffect(() => {
    if (!ligado) return
    const { alvo = window, agora, ouvirOutras = ouvirUsoDeOutraAba } = doAmbiente.current
    const uso = new UsoEntreAbas({
      ...('armazenamento' in doAmbiente.current ? { armazenamento: doAmbiente.current.armazenamento } : {}),
      ...(agora ? { agora } : {}),
    })
    let atual: FaseDoUso = 'em_uso'
    let temporizador: ReturnType<typeof setTimeout> | undefined

    const conferir = () => {
      clearTimeout(temporizador)
      const semUso = uso.semUsoHaMs()
      atual = proximaFase(atual, semUso)
      setFase(atual)
      const falta = msAteAProximaFase(semUso)
      if (falta !== null && atual !== 'fechar') temporizador = setTimeout(conferir, falta + 50)
    }
    const usar = () => {
      if (atual === 'em_uso') uso.usar()
    }
    continuarAgora.current = () => {
      if (atual === 'fechar') return
      uso.continuar()
      conferir()
    }

    for (const evento of EVENTOS_DE_USO) alvo.addEventListener(evento, usar, { capture: true, passive: true })
    const pararDeOuvir = ouvirOutras(conferir)
    document.addEventListener('visibilitychange', conferir)
    conferir()
    return () => {
      clearTimeout(temporizador)
      for (const evento of EVENTOS_DE_USO) alvo.removeEventListener(evento, usar, { capture: true })
      pararDeOuvir()
      document.removeEventListener('visibilitychange', conferir)
      continuarAgora.current = () => undefined
    }
  }, [ligado])

  const continuar = useCallback(() => continuarAgora.current(), [])
  return { fase: ligado ? fase : 'em_uso', continuar }
}
