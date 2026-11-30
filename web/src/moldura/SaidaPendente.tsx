import { useCallback, useEffect } from 'react'
import { useSair } from '../api/consultas.ts'
import { ehErroDaApi } from '../api/erros.ts'
import { ouvirOutrasAbas } from '../sessao/entreAbas.ts'
import { FIM_DA_SESSAO } from '../textos/sessao.ts'
import { Aviso, Botao } from '../ui/index.ts'
import { marcarSaidaPendente, useSaidaPendente } from './fimDaSessao.ts'

/**
 * Tenta de novo a saída que o back não confirmou (fimDaSessao.ts): quando a conexão volta, ou pelo botão. Um 401 também
 * encerra a pendência (a sessão já não existe). Se outra aba saiu ou entrou, o cookie de agora é outro: não há mais o
 * que sair, e tentar derrubaria a conta de quem entrou.
 */
export function useTentarSairDeNovo(): { pendente: boolean; tentar: () => void; tentando: boolean } {
  const pendente = useSaidaPendente()
  const sair = useSair()
  const { mutateAsync, isPending } = sair
  const tentar = useCallback(() => {
    mutateAsync().then(
      () => marcarSaidaPendente(false),
      (erro: unknown) => {
        if (ehErroDaApi(erro) && erro.tipo === 'sem_sessao') marcarSaidaPendente(false)
      },
    )
  }, [mutateAsync])

  useEffect(() => {
    if (!pendente) return
    window.addEventListener('online', tentar)
    return () => window.removeEventListener('online', tentar)
  }, [pendente, tentar])

  useEffect(() => ouvirOutrasAbas(() => marcarSaidaPendente(false)), [])
  return { pendente, tentar, tentando: isPending }
}

/** A frase da saída pendente, com "Tentar sair de novo". Nada aparece quando a saída foi confirmada. */
export function AvisoDeSaidaPendente({
  aparelho,
  controle,
  className,
}: {
  aparelho: 'computador' | 'celular'
  controle: { pendente: boolean; tentar: () => void; tentando: boolean }
  className?: string
}) {
  if (!controle.pendente) return null
  return (
    <Aviso
      tom="falha"
      titulo={FIM_DA_SESSAO.saidaPendenteTitulo(aparelho)}
      className={className}
      acoes={
        <Botao variante="contorno" compacto carregando={controle.tentando} textoCarregando={FIM_DA_SESSAO.saindo} onClick={controle.tentar}>
          {FIM_DA_SESSAO.tentarSairDeNovo}
        </Botao>
      }
    >
      {FIM_DA_SESSAO.saidaPendente}
    </Aviso>
  )
}
