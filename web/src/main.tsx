import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import { novoClienteDeConsultas, ProvedorDosDados } from './api/consultas.ts'
import { ehErroDaApi } from './api/erros.ts'
import { marcarParadoPeloEndereco } from './estilo/movimento.ts'
import './estilo/index.css'
import { encerrarNaAba, SAIDA_DA_SESSAO } from './moldura/fimDaSessao.ts'
import { rotas } from './rotas.tsx'
import { avisarOutrasAbas } from './sessao/entreAbas.ts'

marcarParadoPeloEndereco()

const roteador = createBrowserRouter(rotas)
const consultas = novoClienteDeConsultas()

// Qualquer leitura ou escrita que volte 401 encerra a sessão nesta aba (nada da conta fica na memória) e nas outras,
// e leva a /entrar. Nenhum endereço de volta é guardado (moldura/Sessao.tsx).
function seAEntradaVenceu(erro: unknown): void {
  if (!ehErroDaApi(erro) || erro.tipo !== 'sem_sessao') return
  // Já em /entrar, ou indo para lá (vários pedidos voltam 401 juntos): uma saída basta.
  if (window.location.pathname.startsWith('/entrar')) return
  if (roteador.state.navigation.location?.pathname.startsWith('/entrar')) return
  encerrarNaAba('sessao_caiu', consultas)
  avisarOutrasAbas('saiu')
  void roteador.navigate('/entrar', { replace: true, state: SAIDA_DA_SESSAO })
}
consultas.getQueryCache().subscribe((evento) => {
  // Quem pergunta só "se houver alguém" (a conta no alto do "não encontramos") não manda ninguém para /entrar.
  if (evento.query.meta?.['semDesvio'] === true) return
  if (evento.type === 'updated' && evento.action.type === 'error') seAEntradaVenceu(evento.action.error)
})
consultas.getMutationCache().subscribe((evento) => {
  if (evento.type === 'updated' && evento.action.type === 'error') seAEntradaVenceu(evento.action.error)
})

// Página guardada pelo navegador para o "voltar" (bfcache): ela pode ser de uma conta que já saiu, ou de outra que
// entrou depois nesta aba. Nada dela pode reaparecer: o aplicativo abre de novo, do zero.
window.addEventListener('pageshow', (evento) => {
  if (evento.persisted) window.location.reload()
})

const raiz = document.getElementById('raiz')
if (!raiz) throw new Error('index.html sem o elemento #raiz')

createRoot(raiz).render(
  <StrictMode>
    <ProvedorDosDados consultas={consultas}>
      <RouterProvider router={roteador} />
    </ProvedorDosDados>
  </StrictMode>,
)
