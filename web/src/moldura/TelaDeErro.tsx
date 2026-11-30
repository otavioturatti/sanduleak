import { isRouteErrorResponse, Navigate, useRouteError } from 'react-router'
import { ehErroDaApi } from '../api/erros.ts'
import { ACOES } from '../textos/comuns.ts'
import { ERRO_DA_TELA, textoDoErro } from '../textos/erros.ts'
import { Botao, CeuInteiro, FioNoCeu, ItemNoCeu, LinkBotao } from '../ui/index.ts'
import css from './moldura.module.css'
import { NaoEncontrado } from './NaoEncontrado.tsx'

export interface PropsDaTelaDeFalha {
  /** A falha: o texto vem de src/textos/erros.ts, nunca o código cru. */
  erro?: unknown
  aoTentarDeNovo?: () => void
}

/** Uma falha que tomou a tela inteira: o que houve e o que fazer, sobre o céu. Sem cor de erro. */
export function TelaDeFalha({ erro, aoTentarDeNovo }: PropsDaTelaDeFalha) {
  const texto = ehErroDaApi(erro) ? textoDoErro(erro) : ERRO_DA_TELA
  return (
    <CeuInteiro titulo={texto.titulo} apoio={texto.oQueFazer}>
      <FioNoCeu x={0}>
        <ItemNoCeu estado="futuro" fim py={22} className={css.acoesNoCeu}>
          <Botao onClick={aoTentarDeNovo ?? (() => window.location.reload())}>{ACOES.tentarDeNovo}</Botao>
          <LinkBotao to="/criancas" variante="contorno">
            {ACOES.irParaAsCriancas}
          </LinkBotao>
        </ItemNoCeu>
      </FioNoCeu>
    </CeuInteiro>
  )
}

/** A tela de erro das rotas: o que quebrou ao abrir uma tela. 401 volta para /entrar; 404, "não encontramos". */
export function TelaDeErro() {
  const erro = useRouteError()
  if (ehErroDaApi(erro) && erro.tipo === 'sem_sessao') return <Navigate to="/entrar" replace />
  if ((ehErroDaApi(erro) && erro.tipo === 'nao_encontrado') || (isRouteErrorResponse(erro) && erro.status === 404)) {
    return <NaoEncontrado />
  }
  if (import.meta.env.DEV) console.error(erro)
  return <TelaDeFalha erro={erro} />
}
