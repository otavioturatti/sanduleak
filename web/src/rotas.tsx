// A tabela de rotas, o único lugar (web/src/LEIA.md, "Rotas"). Cada tela carrega só quando é aberta.
// A alça (`handle`) diz à moldura o topo da rota, a seção, o que quem usa precisa poder, para onde "Voltar" leva e o
// nome da tela na aba do navegador.
import type { ComponentType } from 'react'
import { Navigate, Outlet, ScrollRestoration, type RouteObject } from 'react-router'
import { CasaDaCrianca } from './moldura/CasaDaCrianca.tsx'
import { Carregando } from './moldura/Carregando.tsx'
import { Guarda } from './moldura/Guarda.tsx'
import { NaoEncontrado } from './moldura/NaoEncontrado.tsx'
import type { AlcaDaRota } from './moldura/rotas.ts'
import { TelaDeErro } from './moldura/TelaDeErro.tsx'
import { TITULO_DA_ABA } from './textos/sessao.ts'

type Modulo = { default: ComponentType }

/** Rota que carrega a tela sob demanda: o arquivo exporta o componente como padrão. */
function tela(carregar: () => Promise<Modulo>) {
  return async () => ({ Component: (await carregar()).default })
}

function alca(valor: AlcaDaRota): AlcaDaRota {
  return valor
}

function Raiz() {
  return (
    <>
      <Outlet />
      <ScrollRestoration />
    </>
  )
}

const rotasDaCrianca: RouteObject[] = [
  {
    index: true,
    handle: alca({ topo: 'grande', secao: 'linha', exige: 'verLinhaDoTempo', titulo: TITULO_DA_ABA.linhaDoTempo }),
    lazy: tela(() => import('./telas/linha-do-tempo/LinhaDoTempo.tsx')),
  },
  {
    path: 'registro/:documentId',
    handle: alca({ topo: 'tarefa', exige: 'verLinhaDoTempo', voltar: 'linha', titulo: TITULO_DA_ABA.registro }),
    lazy: tela(() => import('./telas/linha-do-tempo/Registro.tsx')),
  },
  {
    path: 'sobre',
    handle: alca({ topo: 'tarefa', exige: 'editarSobre', voltar: 'linha', titulo: TITULO_DA_ABA.sobre }),
    lazy: tela(() => import('./telas/linha-do-tempo/EditarSobre.tsx')),
  },
  {
    path: 'enviar',
    handle: alca({ topo: 'tarefa', exige: 'enviarDocumento', voltar: 'linha', titulo: TITULO_DA_ABA.enviar }),
    lazy: tela(() => import('./telas/enviar/Enviar.tsx')),
  },
  {
    path: 'laudo/:documentId',
    handle: alca({ topo: 'tarefa', exige: 'verLinhaDoTempo', voltar: 'linha', titulo: TITULO_DA_ABA.laudo }),
    lazy: tela(() => import('./telas/enviar/Laudo.tsx')),
  },
  {
    path: 'exames',
    handle: alca({ topo: 'secao', secao: 'exames', exige: 'verExames', titulo: TITULO_DA_ABA.exames }),
    lazy: tela(() => import('./telas/exames/Exames.tsx')),
  },
  {
    path: 'exames/:exameId',
    handle: alca({ topo: 'secao', secao: 'exames', exige: 'verExames', titulo: TITULO_DA_ABA.exames }),
    lazy: tela(() => import('./telas/exames/Grafico.tsx')),
  },
  {
    path: 'escola',
    handle: alca({ topo: 'grande', secao: 'escola', exige: 'verEscola', soEscola: true, titulo: TITULO_DA_ABA.escola }),
    lazy: tela(() => import('./telas/escola/Escola.tsx')),
  },
  {
    path: 'escola/observacao',
    handle: alca({ topo: 'tarefa', exige: 'escreverObservacao', soEscola: true, voltar: 'escola', titulo: TITULO_DA_ABA.novaObservacao }),
    lazy: tela(() => import('./telas/escola/Observacao.tsx')),
  },
]

/** Só no desenvolvimento: todas as peças em todos os estados, para comparar com maquetes/00-sistema.html. */
const rotasDeDesenvolvimento: RouteObject[] = import.meta.env.DEV
  ? [{ path: 'pecas', lazy: tela(() => import('./ui/vitrine/Vitrine.tsx')) }]
  : []

export const rotas: RouteObject[] = [
  {
    path: '/',
    element: <Raiz />,
    errorElement: <TelaDeErro />,
    hydrateFallbackElement: <Carregando emTelaCheia />,
    children: [
      { index: true, element: <Navigate to="/criancas" replace /> },
      { path: 'entrar', lazy: tela(() => import('./telas/entrar/Entrar.tsx')) },
      { path: 'entrar/link', lazy: tela(() => import('./telas/entrar/AbrirLink.tsx')) },
      ...rotasDeDesenvolvimento,
      {
        element: <Guarda />,
        children: [
          { path: 'criancas', lazy: tela(() => import('./telas/criancas/Criancas.tsx')) },
          { path: 'criar', handle: alca({ soResponsavel: true }), lazy: tela(() => import('./telas/criancas/Criar.tsx')) },
          {
            path: 'aguardando/:childId',
            handle: alca({ soResponsavel: true }),
            lazy: tela(() => import('./telas/criancas/Aguardando.tsx')),
          },
          { path: 'sair', lazy: tela(() => import('./telas/entrar/Sair.tsx')) },
          { path: 'c/:childId', element: <CasaDaCrianca />, children: rotasDaCrianca },
        ],
      },
      { path: '*', element: <NaoEncontrado /> },
    ],
  },
]
