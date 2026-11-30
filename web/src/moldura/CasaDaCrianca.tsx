import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { Link, Outlet, useLocation, useMatches } from 'react-router'
import { usePessoas } from '../api/consultas.ts'
import type { Grupo } from '../api/modelos.ts'
import { dataCurta, idade, primeiroNomeDe } from '../dominio/formatar.ts'
import { useArranjo } from '../estilo/arranjo.ts'
import { ACOES } from '../textos/comuns.ts'
import { Constelacao, Conta, Doca, LinkBotao, Nav, Topo, CenaDoFio } from '../ui/index.ts'
import { chaveDaTela, entradaDaTela, marcarTelaAberta, proximaVisita, type VisitaDaTela } from './entradaDaTela.ts'
import { useAlcaDaRota } from './Guarda.tsx'
import css from './moldura.module.css'
import { quemCuida } from './quemCuida.ts'
import { useCriancaDaRota, useSessao } from './Sessao.tsx'
import { tituloComNome, tituloDaAba } from './tituloDaAba.ts'
import { ContextoDaCasa, RECUO_DO_FIO, X_DO_FIO, type AjustesDoTopo, type ContextoDoTopo } from './topoDaCasa.ts'

const APOIO_DE_EXAMES = 'Exames. Só valores conferidos'
/** No topo encolhido da escola, embaixo do nome (maquetes/50-escola.html, rolada-c e rolada-t). */
const APOIO_DA_ESCOLA = 'Página da escola'

/** O respiro do pé da página no computador (moldura.module.css). */
const RESPIRO_DO_PE = 32

/**
 * O respiro do pé no computador: 32 px quando o conteúdo passa da janela; quando o conteúdo cabe nela, só o que sobra
 * até o pé da janela. Assim a página nunca rola uns pixels só por causa do respiro (a regra: só rola quando o conteúdo
 * passa da janela). No telefone o respiro fica fixo, com a doca.
 */
function useRespiroDoPe(ligado: boolean): [(no: HTMLElement | null) => void, number | undefined] {
  const [corpo, setCorpo] = useState<HTMLElement | null>(null)
  const [respiro, setRespiro] = useState<number | undefined>(undefined)
  const ultimo = useRef<number | undefined>(undefined)
  useLayoutEffect(() => {
    if (!ligado || !corpo) return
    const medir = () => {
      const pe = parseFloat(getComputedStyle(corpo).paddingBottom) || 0
      const fim = corpo.getBoundingClientRect().top + window.scrollY + corpo.offsetHeight - pe
      const sobra = Math.floor(window.innerHeight - fim)
      const novo = sobra >= 0 && sobra < RESPIRO_DO_PE ? sobra : RESPIRO_DO_PE
      if (ultimo.current === novo) return
      ultimo.current = novo
      setRespiro(novo)
    }
    medir()
    window.addEventListener('resize', medir)
    const observador = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(medir)
    observador?.observe(corpo)
    return () => {
      window.removeEventListener('resize', medir)
      observador?.disconnect()
    }
  }, [ligado, corpo])
  return [setCorpo, ligado ? respiro : undefined]
}

/**
 * A entrada inteira só na primeira abertura de cada tela da criança na sessão (entradaDaTela.ts). A decisão vale a
 * visita inteira (uma navegação): a tela que se ajusta e redesenha não troca de entrada no meio da animação.
 */
function useVisitaDaTela(childId: string, atrasoDaPrimeira: number): VisitaDaTela {
  const local = useLocation()
  const casamentos = useMatches()
  const chave = chaveDaTela(childId, casamentos[casamentos.length - 1]?.id ?? local.pathname)
  const [visita, setVisita] = useState<VisitaDaTela>(() => proximaVisita(null, local.key, entradaDaTela(chave), atrasoDaPrimeira))
  if (visita.visita !== local.key) setVisita(proximaVisita(visita, local.key, entradaDaTela(chave), atrasoDaPrimeira))
  useEffect(() => {
    marcarTelaAberta(chave)
  }, [chave])
  return visita
}

/** O título da aba do navegador: o da tela (se ela trocou) ou o da rota, com o nome da criança quando pode. */
function useTituloDaCasa(tela: string | undefined, primeiroNome: string | null): void {
  useEffect(() => {
    const antes = document.title
    document.title = tituloDaAba(tela, primeiroNome)
    return () => {
      document.title = antes
    }
  }, [tela, primeiroNome])
}

/**
 * Ao trocar de rota dentro da casa, o foco que ficou perdido (o link clicado sumiu com a tela de antes) vai ao
 * conteúdo, para o teclado e o leitor de tela continuarem dali e não do alto da página. A tela que leva o foco
 * sozinha (o campo da conferência, a âncora da linha do tempo) já levou: aí nada muda.
 */
function useFocoAoTrocarDeRota(pathname: string, principal: { current: HTMLElement | null }): void {
  const rotaAnterior = useRef(pathname)
  useEffect(() => {
    if (rotaAnterior.current === pathname) return
    rotaAnterior.current = pathname
    const quadro = requestAnimationFrame(() => {
      const ativo = document.activeElement
      if (ativo && ativo !== document.body && ativo.isConnected) return
      principal.current?.focus({ preventScroll: true })
    })
    return () => cancelAnimationFrame(quadro)
  }, [pathname, principal])
}

/**
 * A moldura das rotas /c/:childId/...: o topo certo para cada rota (grande na linha do tempo e na escola, com o
 * estado encolhido ao rolar; curto de seção em Exames; curto de tarefa no resto), a navegação, a conta e a doca
 * do telefone. A tela vai dentro de <main>; o fio sai da pipa do topo e desce até a primeira lista dela.
 */
export function CasaDaCrianca() {
  const { pathname } = useLocation()
  const alca = useAlcaDaRota()
  const { eu, criancas } = useSessao()
  const { crianca, perfil } = useCriancaDaRota()
  const arranjo = useArranjo()
  const [corpo, respiro] = useRespiroDoPe(arranjo === 'computador')
  const tipo = alca.topo ?? 'tarefa'
  const [registro, setRegistro] = useState<{ caminho: string; ajustes: AjustesDoTopo }>({ caminho: '', ajustes: {} })
  const [tituloDaTela, setTituloDaTela] = useState<{ caminho: string; titulo: string | undefined }>({ caminho: '', titulo: undefined })
  const [filtro, setFiltro] = useState<Grupo | null>(null)
  const principal = useRef<HTMLElement | null>(null)
  // Os ajustes de uma tela valem só na rota dela: ao trocar de rota, o topo volta ao padrão até a tela nova dizer.
  const ajustes = registro.caminho === pathname ? registro.ajustes : {}
  const definir = useCallback((caminho: string, novos: AjustesDoTopo) => setRegistro({ caminho, ajustes: novos }), [])
  const definirTitulo = useCallback((caminho: string, titulo: string | undefined) => setTituloDaTela({ caminho, titulo }), [])

  const childId = crianca?.id ?? ''
  const grande = tipo === 'grande'
  const pessoas = usePessoas(childId)
  const xDoFio = ajustes.xDoFio ?? X_DO_FIO[tipo]
  const recuoDoFio = ajustes.recuoDoFio ?? RECUO_DO_FIO[tipo]
  const visita = useVisitaDaTela(childId, grande ? 0.9 : 0.3)
  const primeiroNome = crianca ? primeiroNomeDe(crianca.nome) : null
  useTituloDaCasa(
    (tituloDaTela.caminho === pathname ? tituloDaTela.titulo : undefined) ?? alca.titulo,
    tituloComNome(perfil) ? primeiroNome : null,
  )
  useFocoAoTrocarDeRota(pathname, principal)
  const refDoCorpo = useCallback(
    (no: HTMLElement | null) => {
      corpo(no)
      principal.current = no
    },
    [corpo],
  )

  const contexto = useMemo<ContextoDoTopo>(
    () => ({ definir, definirTitulo, entrada: visita.entrada, tipo, xDoFio, recuoDoFio, filtro, setFiltro }),
    [definir, definirTitulo, visita.entrada, tipo, xDoFio, recuoDoFio, filtro],
  )

  if (!crianca || primeiroNome === null) return null
  const pode = crianca.pode
  const naEscola = alca.secao === 'escola'
  const telefone = arranjo === 'telefone'
  const conta = <Conta nome={eu.nome} quantasCriancas={criancas.length} />
  // A navegação só existe com mais de uma seção: quem não vê Exames (nível essencial) e a escola, que tem uma tela
  // só, ficam sem ela, no topo e na doca.
  const comNavegacao = !naEscola && pode.verExames
  const nav = comNavegacao ? <Nav childId={childId} comExames /> : undefined
  const comoEnviar = ajustes.enviar ?? 'principal'
  const enviar =
    pode.enviarDocumento && !naEscola && comoEnviar !== 'oculto' ? (
      <LinkBotao to={`/c/${childId}/enviar`} variante={comoEnviar}>
        {ACOES.enviarDocumento}
      </LinkBotao>
    ) : undefined

  const idadeDaCrianca = !naEscola && crianca.nascimento ? idade(crianca.nascimento) : undefined
  const apoioDoTopoGrande =
    idadeDaCrianca && crianca.nascimento
      ? telefone
        ? idadeDaCrianca
        : `${idadeDaCrianca}, nasceu em ${dataCurta(crianca.nascimento)}`
      : undefined
  // Encolhido: a escola diz de que página se trata; a casa da família e da saúde, a idade (no telefone, só o aviso).
  const apoioEncolhido = naEscola ? APOIO_DA_ESCOLA : telefone ? undefined : idadeDaCrianca

  const estrelas = pessoas.data?.estrelas
  // A escola e o nível essencial não veem nomes na constelação (maquetes/revisao/rodada-2.md).
  const comNomes = perfil?.papel === 'responsavel' || (perfil?.papel === 'profissional' && perfil.nivel === 'tudo')
  const quem = pessoas.data ? quemCuida(pessoas.data, comNomes) : undefined
  const constelacao =
    grande && estrelas ? (
      <Constelacao
        estrelas={estrelas}
        forma={telefone ? 'linha' : 'caixa'}
        reduzida={!telefone}
        quem={telefone ? (perfil?.papel === 'escola' ? { escola: 'você' } : undefined) : quem}
        filtro={ajustes.constelacaoFiltra ? { escolhido: filtro, aoEscolher: setFiltro } : undefined}
      />
    ) : undefined

  const voltarPadrao = alca.voltar === 'escola' ? `/c/${childId}/escola` : `/c/${childId}`
  const voltar =
    tipo === 'tarefa'
      ? (ajustes.voltar ?? {
          para: voltarPadrao,
          texto: alca.voltar === 'escola' ? ACOES.voltarParaAEscola : ACOES.voltarALinhaDoTempo,
        })
      : undefined

  const aviso = ajustes.aviso ? (
    <Link to={ajustes.aviso.para}>{telefone ? (ajustes.aviso.textoCurto ?? ajustes.aviso.texto) : ajustes.aviso.texto}</Link>
  ) : undefined
  // Tarefa não leva a conta, só "Voltar". A da escola leva, no computador: o computador da escola é de uso comum, e
  // "Sair" fica à vista também enquanto a professora escreve (maquetes/50-escola.html, observacao-c).
  const contaNaTarefa = alca.voltar === 'escola' && !telefone

  // A doca do telefone: nas seções, a navegação e "Enviar documento"; na escola, a ação que a tela pedir.
  // Nas telas de tarefa a doca é da própria tela (a ação da tarefa).
  const acaoDaDoca = ajustes.acaoDaDoca
  const doca =
    tipo === 'tarefa' ? null : naEscola ? (
      acaoDaDoca ? (
        <Doca>
          <LinkBotao to={acaoDaDoca.para} cheio alto>
            {acaoDaDoca.texto}
          </LinkBotao>
        </Doca>
      ) : null
    ) : comNavegacao || enviar ? (
      <Doca>
        {comNavegacao ? <Nav childId={childId} comExames naDoca /> : null}
        {enviar}
      </Doca>
    ) : null

  return (
    <ContextoDaCasa.Provider value={contexto}>
      <CenaDoFio chave={visita.chaveDaCena} atraso={visita.atraso} className={css.casa} data-entrada={visita.entrada}>
        <a className={css.pular} href="#conteudo">
          Pular para o conteúdo
        </a>
        <Topo
          tipo={tipo}
          nome={crianca.nome}
          nomeCurto={primeiroNome}
          apoio={grande ? apoioDoTopoGrande : (ajustes.apoio ?? (alca.secao === 'exames' ? APOIO_DE_EXAMES : undefined))}
          apoio2={ajustes.apoio2}
          nav={nav}
          conta={tipo === 'tarefa' && !contaNaTarefa ? undefined : conta}
          acao={grande ? enviar : undefined}
          aviso={aviso}
          apoioEncolhido={grande ? apoioEncolhido : undefined}
          dica={grande ? ajustes.dica : undefined}
          constelacao={constelacao}
          voltar={voltar}
          xDoFio={xDoFio}
        />
        <main
          id="conteudo"
          ref={refDoCorpo}
          className={[css.corpo, ajustes.naJanela ? css.corpoNaJanela : null].filter(Boolean).join(' ')}
          style={respiro === undefined ? undefined : ({ '--respiro-do-pe': `${respiro}px` } as CSSProperties)}
          tabIndex={-1}
        >
          <Outlet />
        </main>
        {doca}
      </CenaDoFio>
    </ContextoDaCasa.Provider>
  )
}
