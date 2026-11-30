// As decisões da conferência, guardadas na hora, uma por item. A tela acompanha cada pedido até o back responder:
// enquanto houver decisão a caminho, ou uma que falhou e não foi refeita nem desfeita, "Confirmar laudo" não liga
// (só se confirma o que o back já aceitou). Cada pedido é acompanhado sozinho: a falha de um não some quando outro
// começa, e a resposta velha de um item não apaga a mais nova dele.
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Decisao } from '../../../contrato/codigos.ts'
import { useDecidir } from '../../api/consultas.ts'
import { ehErroDaApi, ErroDaApi } from '../../api/erros.ts'
import type { ItemDaConferencia } from '../../api/modelos.ts'

export interface DecisoesDaTela {
  /** Guarda a decisão. Resolve verdadeiro quando o back aceitou; falso quando falhou (a falha fica em `falhaDe`). */
  guardar: (item: ItemDaConferencia, decisao: Decisao, valorCorrigido?: number) => Promise<boolean>
  guardando: (itemId: string) => boolean
  falhaDe: (itemId: string) => ErroDaApi | null
  /** A pessoa desistiu de mudar o valor que falhou: a tela volta ao que o back tem, sem a falha. */
  esquecerFalha: (itemId: string) => void
  /** Decisões que saíram e ainda não voltaram. */
  aCaminho: number
  /** Os itens cuja última decisão falhou, na ordem em que falharam. */
  naoGuardados: readonly string[]
}

function comoErroDaApi(erro: unknown): ErroDaApi {
  return ehErroDaApi(erro) ? erro : new ErroDaApi('servidor', 0, null, 'decidir')
}

export function useDecisoes(documentId: string): DecisoesDaTela {
  const { mutateAsync } = useDecidir()
  const [aCaminho, setACaminho] = useState<Record<string, number>>({})
  const [falhas, setFalhas] = useState<Record<string, ErroDaApi>>({})
  const ultimoPedido = useRef(new Map<string, number>())
  const contador = useRef(0)

  const guardar = useCallback(
    async (item: ItemDaConferencia, decisao: Decisao, valorCorrigido?: number): Promise<boolean> => {
      contador.current += 1
      const pedido = contador.current
      ultimoPedido.current.set(item.id, pedido)
      setFalhas(({ [item.id]: _, ...resto }) => resto)
      setACaminho((antes) => ({ ...antes, [item.id]: (antes[item.id] ?? 0) + 1 }))
      const corrigido = decisao === 'corrigido'
      try {
        await mutateAsync({
          documentId,
          itemId: item.id,
          decisao,
          valorCorrigido: corrigido ? valorCorrigido : undefined,
          // O back corrigido exige a unidade em que o valor vai (a de Exames, para a qual a tela já converteu); o de
          // hoje ignora o campo. Vai sempre que a tela sabe a unidade.
          unidadeCorrigida: corrigido ? item.unidadeGuardada : undefined,
        })
        return true
      } catch (erro) {
        if (ultimoPedido.current.get(item.id) === pedido) setFalhas((antes) => ({ ...antes, [item.id]: comoErroDaApi(erro) }))
        return false
      } finally {
        setACaminho(({ [item.id]: quantos = 0, ...resto }) => (quantos > 1 ? { ...resto, [item.id]: quantos - 1 } : resto))
      }
    },
    [documentId, mutateAsync],
  )

  const esquecerFalha = useCallback((itemId: string) => setFalhas(({ [itemId]: _, ...resto }) => resto), [])

  return {
    guardar,
    guardando: (itemId) => (aCaminho[itemId] ?? 0) > 0,
    falhaDe: (itemId) => falhas[itemId] ?? null,
    esquecerFalha,
    aCaminho: Object.values(aCaminho).reduce((soma, n) => soma + n, 0),
    naoGuardados: Object.keys(falhas),
  }
}

/** A busca das leituras, como a tela a vê: para pedir de novo e saber quando a resposta chegou. */
export interface BuscaDasLeituras {
  /** Instante da última resposta que chegou (dataUpdatedAt da consulta). */
  lidoEm: number
  buscando: boolean
  comErro: boolean
  buscarDeNovo: () => void
}

/**
 * Desistir de um valor que falhou (Cancelar) deixa a tela com o que ela tinha antes; o que o back guardou de fato só
 * se sabe lendo de novo. Até a nova leitura chegar, `relendo` é verdadeiro e "Confirmar laudo" não liga. Se a busca
 * for interrompida (outra decisão começou), ela é pedida de novo; se falhar, o aviso da busca oferece "Buscar de
 * novo", e a resposta que chegar solta o botão.
 */
export function useReleitura(busca: BuscaDasLeituras): { relendo: boolean; pedirReleitura: () => void } {
  const [desde, setDesde] = useState<number | null>(null)
  const relendo = desde !== null && busca.lidoEm < desde
  const { buscando, comErro, buscarDeNovo } = busca
  useEffect(() => {
    if (relendo && !buscando && !comErro) buscarDeNovo()
  }, [relendo, buscando, comErro, buscarDeNovo])
  const pedirReleitura = useCallback(() => setDesde(Date.now()), [])
  return { relendo, pedirReleitura }
}
