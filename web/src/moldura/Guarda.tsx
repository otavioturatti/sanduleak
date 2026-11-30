import { useQueryClient } from '@tanstack/react-query'
import { Fragment, useEffect, useRef } from 'react'
import { Navigate, Outlet, useLocation, useMatches, useNavigate } from 'react-router'
import { primeiroNomeDe } from '../dominio/formatar.ts'
import { ouvirOutrasAbas } from '../sessao/entreAbas.ts'
import { identidadeDaSessao, lerContaDoCookie, mesmaConta } from './contaDoCookie.ts'
import { encerrarNaAba, SAIDA_DA_SESSAO } from './fimDaSessao.ts'
import { decidirRota, ehContaDeEscola, ehContaDeFamilia } from './permissoes.ts'
import { ehAlcaDaRota, type AlcaDaRota } from './rotas.ts'
import { NaoEncontrado } from './NaoEncontrado.tsx'
import { SaidaPorFaltaDeUso } from './SaidaPorFaltaDeUso.tsx'
import { Sessao, useCriancaDaRota, useSessao } from './Sessao.tsx'

/** A alça da rota mais funda que tem uma (a tela aberta). */
export function useAlcaDaRota(): AlcaDaRota {
  const casamentos = useMatches()
  for (let i = casamentos.length - 1; i >= 0; i -= 1) {
    const alca = casamentos[i]?.handle
    if (ehAlcaDaRota(alca)) return alca
  }
  return {}
}

function Porteiro() {
  const alca = useAlcaDaRota()
  const { pathname } = useLocation()
  const { eu, criancas } = useSessao()
  const { childId, crianca } = useCriancaDaRota()
  const decisao = decidirRota({
    caminho: pathname,
    alca,
    contaDeFamilia: ehContaDeFamilia(eu.tipoDeConta, criancas),
    childId,
    crianca,
  })
  if (decisao.tipo === 'nao_encontrado') return <NaoEncontrado />
  if (decisao.tipo === 'ir') return <Navigate to={decisao.para} replace />
  // Trocar de criança desmonta tudo o que era da outra: rascunho, filtro, item aberto.
  return (
    <Fragment key={childId ?? ''}>
      <Outlet />
    </Fragment>
  )
}

/** A conta de escola sai sozinha por falta de uso, em qualquer tela em que esteja (relogioDeUso.ts). */
function RelogioDaConta() {
  const { eu, criancas } = useSessao()
  const { crianca } = useCriancaDaRota()
  if (!ehContaDeEscola(eu, criancas)) return null
  return <SaidaPorFaltaDeUso primeiroNome={crianca ? primeiroNomeDe(crianca.nome) : null} />
}

/**
 * A conta saiu em outra aba (por "Sair", por falta de uso, por um 401): esta aba apaga o que era dela e vai para
 * /entrar, fora da Guarda. Alguém entrou em outra aba: a aba relê quem é a conta do cookie (contaDoCookie.ts). Se é a
 * mesma conta, nada muda, e o que a pessoa digitava aqui continua. Se a conta mudou, esta aba não pode seguir mostrando
 * (nem mandando pedidos em nome de) a de antes: ela apaga tudo e abre de novo, do zero, pela lista de crianças de quem
 * entrou (apagar a memória das consultas não faz a Sessão, que continua montada, buscar de novo). Sem resposta do back,
 * nada muda: o próximo pedido da tela diz o que houve.
 */
function OutrasAbas() {
  const consultas = useQueryClient()
  const navegar = useNavigate()
  const { eu, criancas } = useSessao()
  const contaDaAba = useRef(identidadeDaSessao(eu, criancas))
  useEffect(() => {
    contaDaAba.current = identidadeDaSessao(eu, criancas)
  }, [eu, criancas])
  useEffect(
    () =>
      ouvirOutrasAbas((aviso) => {
        if (aviso === 'saiu') {
          encerrarNaAba('outra_aba', consultas)
          void navegar('/entrar', { replace: true, state: SAIDA_DA_SESSAO })
          return
        }
        const antes = contaDaAba.current
        lerContaDoCookie().then(
          (agora) => {
            if (mesmaConta(antes, agora)) return
            encerrarNaAba('outra_aba', consultas)
            window.location.replace('/criancas')
          },
          () => undefined,
        )
      }),
    [consultas, navegar],
  )
  return null
}

/**
 * A porta das rotas de conta aberta: sem entrada, leva para /entrar; numa rota de criança, leva quem não pode
 * ver para a tela certa (a casa da criança, o aguardando, a lista). Decide antes de desenhar a rota: nada da tela
 * aparece para quem vai ser levado a outra.
 */
export function Guarda() {
  return (
    <Sessao>
      <OutrasAbas />
      <RelogioDaConta />
      <Porteiro />
    </Sessao>
  )
}
