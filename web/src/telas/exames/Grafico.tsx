// Exames: o gráfico de um exame (maquetes/40-exames.html). 320 px de valor no computador, o fio como eixo do tempo
// embaixo, a linha com o mesmo traço do fio parando antes de cada ponto, o valor escrito em cada ponto, as datas e o
// laboratório de cada coleta. A escala é a mesma em todo exame (um quarto abaixo do menor a um quarto acima do maior)
// e é dita na tela. Tocar num ponto abre o valor, com a referência impressa naquele laudo, como texto. Embaixo, a
// tabela equivalente, com as mesmas ações. Nada aqui interpreta valor: sem faixa, sem limite, sem cor por valor.
import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
  type Ref,
} from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import type * as e from '../../../contrato/esquemas.ts'
import { chaves, useSerie } from '../../api/consultas.ts'
import type { PontoDaSerie, Serie } from '../../api/modelos.ts'
import {
  desenharGrande,
  faixaDoTempo,
  lugarDoBalao,
  lugarDoResumo,
  medidasDoGrande,
  tempoDosExames,
  type DesenhoGrande,
  type LugarDoBalao,
  type MedidasDoGrande,
  type PedidoDoGrafico,
  type PontoDoGrafico,
} from '../../dominio/curva/grafico.ts'
import { casasDe, dataCurta } from '../../dominio/formatar.ts'
import { useLargura } from '../../dominio/curva/medir.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import comum from '../../estilo/comum.module.css'
import { Carregando } from '../../moldura/Carregando.tsx'
import { useCriancaDaRota } from '../../moldura/Sessao.tsx'
import { useAjustarTopo } from '../../moldura/topoDaCasa.ts'
import { ACOES } from '../../textos/comuns.ts'
import { NAO_ENCONTRADO } from '../../textos/erros.ts'
import { Botao, Folha, LinkBotao } from '../../ui/index.ts'
import { mostraOBaixar, useBaixarComCodigo, type ControleDoBaixar } from '../../moldura/Baixar.tsx'
import { FalhaNaBusca } from '../../moldura/FalhaNaBusca.tsx'
import { BAIXAR } from '../../textos/baixar.ts'
import { ConteudoDoBaixar } from './Baixar.tsx'
import { EntradaDoEixo } from './EntradaDoEixo.tsx'
import { FolhaNoFio } from './FolhaNoFio.tsx'
import doFio from './exames.module.css'
import css from './grafico.module.css'
import { apagarDestaque, laudoDoPonto, marcarEntrada, primeiraEntrada, type Destaque, type OrigemDoDestaque } from './regras.ts'
import {
  EXAMES,
  FALHA,
  GRAFICO,
  enviadoPorCurto,
  laboratorioCurto,
  notaDoEnvio,
  pontaDaEscala,
  quemEnviouFrase,
  rotuloDoPonto,
  valorDoExame,
} from './textos.ts'

export default function Grafico() {
  const { crianca, perfil } = useCriancaDaRota()
  const childId = crianca?.id ?? ''
  const { exameId = '' } = useParams()
  const serie = useSerie(childId, exameId)
  const telefone = useArranjo() === 'telefone'
  // Na falha, "Tentar de novo" é o principal e "Enviar documento" da doca fica de contorno.
  const falhou = serie.isError && serie.error.tipo !== 'nao_encontrado'
  useAjustarTopo({ ...(telefone ? { apoio: EXAMES.titulo } : {}), ...(falhou ? { enviar: 'contorno' as const } : {}) })
  const paraALista = `/c/${childId}/exames`

  if (serie.isPending) return <Carregando texto={CARREGANDO_O_GRAFICO} />
  if (falhou) {
    return (
      <FalhaNaBusca
        cabecalho={
          <>
            <CabecalhoCurto para={paraALista} />
            <div className={doFio.antesDoFio} />
          </>
        }
        classeDaTela={doFio.tela}
        classeDoFio={doFio.fioReto}
        titulo={FALHA.grafico}
        nivel="h2"
        erro={serie.error}
        aoTentarDeNovo={() => void serie.refetch()}
        tentando={serie.isFetching}
      />
    )
  }
  // 404 vale para "não existe" e para "sem permissão"; e o back responde a série vazia para qualquer código. A lista
  // só leva a exame com valor, então o que chega aqui sem ponto é endereço digitado: "não encontramos", sem dizer qual.
  if (serie.isError || serie.data.pontos.length === 0) {
    return (
      <FolhaNoFio cabecalho={<CabecalhoCurto para={paraALista} />} titulo={NAO_ENCONTRADO.titulo} nivel="h2">
        <p>{NAO_ENCONTRADO.oQueFazer}</p>
        <div className={css.bAcoes}>
          <LinkBotao to={paraALista}>{GRAFICO.todos}</LinkBotao>
        </div>
      </FolhaNoFio>
    )
  }
  return (
    <GraficoDoExame
      serie={serie.data}
      childId={childId}
      confereTambem={perfil?.papel === 'profissional' && perfil.nivel === 'tudo'}
    />
  )
}

const CARREGANDO_O_GRAFICO = 'Buscando o gráfico'

/** O cabeçalho quando não há gráfico para mostrar: o caminho de volta para a lista. */
function CabecalhoCurto({ para }: { para: string }) {
  return (
    <div className={css.cab} style={{ minHeight: 0 }}>
      <LinkBotao className={css.volta} to={para} variante="neutro" compacto>
        {GRAFICO.voltar}
      </LinkBotao>
    </div>
  )
}

/**
 * As datas de todos os exames, se a lista já foi lida nesta visita: com elas a mesma data cai no mesmo x da lista.
 * Só lê o que já está na memória: abrir o gráfico direto não faz uma leitura a mais.
 */
function useDatasDaLista(childId: string): string[] {
  const consultas = useQueryClient()
  const bruto = consultas.getQueryData<e.Exames>(chaves.exames(childId))
  return useMemo(() => (bruto?.items ?? []).flatMap((item) => (item.pontos ?? []).map((p) => p.dataColeta)), [bruto])
}

interface PropsDoGrafico {
  serie: Serie
  childId: string
  /** Quem olha é o médico nível tudo: o laudo da família ainda sem a conferência dele abre na tela de conferir. */
  confereTambem: boolean
}

function GraficoDoExame({ serie, childId, confereTambem }: PropsDoGrafico) {
  const arranjo = useArranjo()
  const telefone = arranjo === 'telefone'
  const [medir, largura] = useLargura<HTMLDivElement>()
  const [figura, setFigura] = useState<HTMLElement | null>(null)
  // No computador o traço do gráfico acompanha a janela (de 160 a 320 px): o eixo do tempo, as datas e a frase da
  // escala ficam à vista sem rolar; a tabela, que repete tudo, fica embaixo.
  const [traco, setTraco] = useState<number | undefined>(undefined)
  const medidas = useMemo(() => medidasDoGrande(arranjo, telefone ? undefined : traco), [arranjo, telefone, traco])
  const [escolhido, setEscolhido] = useState<number | null>(null)
  // O ponto em destaque: sob o mouse, com o foco do teclado ou com a linha dele na tabela sob o mouse ou o foco. Ele
  // acende e mostra o resumo curto; o clique no ponto continua abrindo o balão.
  const [sobre, setSobre] = useState<Destaque | null>(null)
  const destacar = useCallback((indice: number, origem: OrigemDoDestaque) => setSobre({ indice, origem }), [])
  const apagar = useCallback((indice: number, origem: OrigemDoDestaque) => setSobre((atual) => apagarDestaque(atual, indice, origem)), [])
  // A linha se desenha trecho por trecho só na primeira vez que o gráfico desta criança abre nesta visita.
  const [primeiraVez] = useState(() => primeiraEntrada(childId))
  useEffect(() => marcarEntrada(childId), [childId])
  const baixar = useBaixarComCodigo()
  const abridor = useRef<HTMLElement | SVGElement | null>(null)
  const pontos = useRef<(SVGGElement | null)[]>([])
  const idDaDescricao = useId()
  const idDaEscala = useId()
  const datasDaLista = useDatasDaLista(childId)

  const casas = serie.casasDecimais
  const formatar = useCallback((valor: number) => valorDoExame(valor, casas), [casas])
  const tempo = useMemo(
    () => (largura > 0 ? tempoDosExames([...datasDaLista, ...serie.pontos.map((p) => p.dataColeta)], largura, arranjo) : null),
    [datasDaLista, serie.pontos, largura, arranjo],
  )
  const pedido = useMemo<PedidoDoGrafico | null>(() => {
    if (!tempo) return null
    return {
      valores: serie.pontos.map((p) => ({ dataColeta: p.dataColeta, valor: p.valor, laboratorio: laboratorioCurto(p.laboratorio) })),
      tempo,
      largura,
      arranjo,
      escolhido,
      formatar,
      formatarMarca: (m) => valorDoExame(m, Math.max(casas ?? 0, casasDe(m))),
      unidade: serie.unidade,
      medidas,
    }
  }, [tempo, serie.pontos, serie.unidade, largura, arranjo, escolhido, formatar, casas, medidas])

  // O balão (computador) fica acima do ponto; quando em cima não cabe, desce, e o valor do ponto sobe.
  const [alturaDoBalao, setAlturaDoBalao] = useState(ALTURA_INICIAL_DO_BALAO)
  // Quanto o balão pode subir acima do gráfico: sobre o nome do exame sim, mas nunca sobre "Voltar para todos os exames".
  const [livreAcima, setLivreAcima] = useState(112)
  const ponto = escolhido === null ? null : (serie.pontos[escolhido] ?? null)
  const noBaixar = mostraOBaixar(baixar.fase)
  const larguraDoBalao = ponto ? larguraDoBalaoPara(ponto, noBaixar, confereTambem, largura) : 0
  const primeiro = useMemo(() => (pedido ? desenharGrande(pedido) : null), [pedido])
  const posicao = escolhido === null ? null : (primeiro?.pontos[escolhido] ?? null)
  const lugar =
    !telefone && posicao && primeiro
      ? lugarDoBalao({
          ponto: posicao,
          linha: primeiro.pontos,
          larguraDoBalao,
          alturaDoBalao,
          minimo: 104,
          maximo: largura - 40,
          // O balão pode subir sobre o cabeçalho (o nome do exame fica à esquerda), mas não sobre o topo escuro.
          topoMinimo: -livreAcima,
        })
      : null
  const ladoDoBalao = lugar?.lado
  const sobraDoBalao = lugar && lugar.lado === 'abaixo' ? Math.max(0, Math.ceil(lugar.y + alturaDoBalao - medidas.altura + 12)) : 0
  const desenho = useMemo(
    () => (pedido && ladoDoBalao === 'abaixo' ? desenharGrande({ ...pedido, rotuloDoEscolhido: 'cima' }) : primeiro),
    [pedido, ladoDoBalao, primeiro],
  )

  const paraOLaudo = useCallback((ponto: PontoDaSerie) => laudoDoPonto(ponto, childId, confereTambem), [childId, confereTambem])

  const abrir = useCallback(
    (indice: number, comBaixar = false) => {
      const ativo = document.activeElement
      abridor.current = ativo instanceof HTMLElement || ativo instanceof SVGElement ? ativo : null
      setEscolhido(indice)
      const ponto = serie.pontos[indice]
      if (comBaixar && ponto) baixar.comecar({ tipo: 'laudo', documentId: ponto.documentId })
      else baixar.parar()
    },
    [baixar, serie.pontos],
  )

  const fechar = useCallback(() => {
    setEscolhido(null)
    baixar.parar()
    const voltar = abridor.current
    abridor.current = null
    // O foco volta para onde estava: o ponto ou a linha da tabela que abriu.
    requestAnimationFrame(() => voltar?.focus())
  }, [baixar])

  const aoTeclar = (evento: KeyboardEvent<SVGGElement>, indice: number) => {
    if (evento.key === 'Enter' || evento.key === ' ') {
      evento.preventDefault()
      abrir(indice)
    } else if (evento.key === 'ArrowRight' || evento.key === 'ArrowLeft') {
      evento.preventDefault()
      const proximo = indice + (evento.key === 'ArrowRight' ? 1 : -1)
      pontos.current[proximo]?.focus()
    }
  }

  const dominio = desenho?.dominio ?? null
  const unidade = serie.unidade
  const comReferencias = serie.referencias.length > 1
  const caixaDasReferencias = useRef<HTMLElement | null>(null)
  const referencias = comReferencias ? (
    <ReferenciasImpressas serie={serie} ref={caixaDasReferencias} atras={!telefone && escolhido !== null} />
  ) : null

  // No computador as referências ficam no alto, à direita, sobre a parte de cima do gráfico. Se um valor escrito
  // cairia embaixo delas, o gráfico desce o necessário: nenhum texto fica em cima de outro.
  const [empurrar, setEmpurrar] = useState(0)
  useLayoutEffect(() => {
    const caixa = caixaDasReferencias.current
    if (!caixa || !figura || !desenho || getComputedStyle(caixa).position !== 'absolute') {
      setEmpurrar(0)
      return
    }
    const borda = caixa.getBoundingClientRect()
    const altoDaFigura = figura.getBoundingClientRect().top - empurrar
    const baseDaCaixa = borda.bottom - altoDaFigura
    let sobra = 0
    for (const p of desenho.pontos) {
      if (p.x + 30 < borda.left || p.x - 30 > borda.right) continue
      const alto = Math.min(p.y - 22, p.rotulo ? p.rotulo.y - 22 : p.y)
      sobra = Math.max(sobra, baseDaCaixa + 8 - alto)
    }
    setEmpurrar(Math.ceil(sobra))
  }, [desenho, figura, empurrar])

  // O alto da figura na página (sem o empurrão das referências) e a janela dizem quanto traço cabe: embaixo dele vêm o
  // eixo e as datas (150 px com o respiro de cima) e a frase da escala (uns 34).
  useLayoutEffect(() => {
    if (telefone || !figura) return
    const medir = () => {
      const alto = figura.getBoundingClientRect().top + window.scrollY - empurrar
      const novo = Math.round(window.innerHeight - alto - 184)
      setTraco((antes) => (antes === novo ? antes : novo))
    }
    medir()
    window.addEventListener('resize', medir)
    return () => window.removeEventListener('resize', medir)
  }, [telefone, figura, empurrar])

  useLayoutEffect(() => {
    const voltar = figura?.parentElement?.querySelector<HTMLElement>('[data-voltar]')
    if (!figura || !voltar) return
    setLivreAcima(Math.max(0, Math.floor(figura.getBoundingClientRect().top - voltar.getBoundingClientRect().bottom - 12)))
  }, [figura, empurrar, largura])

  return (
    <div className={css.tela} ref={medir}>
      <div className={comReferencias && !telefone ? css.cabComReferencias : undefined}>
        <div className={css.cab}>
          <LinkBotao className={css.volta} to={`/c/${childId}/exames`} variante="neutro" compacto data-voltar="">
            {GRAFICO.voltar}
          </LinkBotao>
          <h2 className={`${css.redonda} ${css.titulo}`}>{serie.nome}</h2>
          <p className={css.meta}>{telefone ? GRAFICO.meta(unidade, serie.pontos).replace(/\.$/, '') : GRAFICO.meta(unidade, serie.pontos)}</p>
          {telefone ? null : referencias}
        </div>
      </div>

      <figure
        className={css.grafico}
        ref={setFigura}
        // Balão aberto embaixo do ponto e mais comprido que o gráfico: a figura abre espaço para ele, e a frase da escala
        // desce em vez de ficar coberta.
        style={{ height: medidas.altura, marginTop: empurrar || undefined, marginBottom: sobraDoBalao || undefined }}
      >
        {desenho ? (
          <svg
            className={primeiraVez ? css.primeiraVez : undefined}
            width={largura}
            height={medidas.altura}
            viewBox={`0 0 ${largura} ${medidas.altura}`}
            role="group"
            aria-label={GRAFICO.nome(serie.nome, unidade)}
            aria-describedby={`${idDaDescricao} ${idDaEscala}`}
          >
            <desc id={idDaDescricao}>{GRAFICO.descricao}</desc>
            <RotulosDoGrafico desenho={desenho} />
            {desenho.trechos.map((d, i) => (
              <path key={i} className={css.trecho} d={d} pathLength={1} style={{ '--d': `${2.2 + i * 0.35}s` } as CSSProperties} />
            ))}
            {desenho.pontos.map((p, i) => {
              const daSerie = serie.pontos[i]!
              return (
                <g
                  key={`${daSerie.documentId}-${i}`}
                  ref={(no) => {
                    pontos.current[i] = no
                  }}
                  className={css.pontoG}
                  role="button"
                  tabIndex={0}
                  aria-haspopup="dialog"
                  aria-expanded={escolhido === i}
                  aria-label={rotuloDoPonto(daSerie, formatar(daSerie.valor), unidade)}
                  onClick={() => (escolhido === i ? fechar() : abrir(i))}
                  onKeyDown={(evento) => aoTeclar(evento, i)}
                  // No toque não há resumo: no telefone o toque já abre a folha, e num tablet o toque abre o balão.
                  onPointerEnter={(evento) => {
                    if (!telefone && evento.pointerType === 'mouse') destacar(i, 'mouse')
                  }}
                  onPointerLeave={(evento) => {
                    if (evento.pointerType === 'mouse') apagar(i, 'mouse')
                  }}
                  onFocus={(evento) => {
                    if (!telefone && evento.currentTarget.matches(':focus-visible')) destacar(i, 'teclado')
                  }}
                  onBlur={() => apagar(i, 'teclado')}
                >
                  <AlvoDoPonto ponto={p} destacado={sobre?.indice === i} />
                </g>
              )
            })}
          </svg>
        ) : null}
        {!telefone && sobre && escolhido === null && desenho && serie.pontos[sobre.indice] && desenho.pontos[sobre.indice] ? (
          <ResumoDoPonto
            ponto={serie.pontos[sobre.indice]!}
            posicao={desenho.pontos[sobre.indice]!}
            pontos={desenho.pontos}
            largura={largura}
            medidas={medidas}
            formatar={formatar}
            unidade={unidade}
            origem={sobre.origem}
          />
        ) : null}
        {ponto && posicao && lugar ? (
          <Balao
            ponto={ponto}
            x={posicao.x}
            lugar={lugar}
            larguraDoBalao={larguraDoBalao}
            alturaDaFigura={medidas.altura}
            altura={alturaDoBalao}
            aoMedir={setAlturaDoBalao}
            formatar={formatar}
            unidade={unidade}
            laudo={paraOLaudo(ponto)}
            confereTambem={confereTambem}
            baixar={baixar}
            aoFechar={fechar}
            pontosDoGrafico={pontos.current}
          />
        ) : null}
      </figure>

      <p className={css.escala} id={idDaEscala}>
        {dominio
          ? (telefone ? GRAFICO.escalaTelefone : GRAFICO.escala)(pontaDaEscala(dominio[0], casas), pontaDaEscala(dominio[1], casas), unidade)
          : null}
      </p>

      {telefone ? (
        <TabelaDoTelefone serie={serie} formatar={formatar} aoAbrir={abrir} />
      ) : (
        <Tabela
          serie={serie}
          formatar={formatar}
          paraOLaudo={paraOLaudo}
          aoBaixar={(i) => abrir(i, true)}
          aberto={escolhido}
          aoDestacar={(i) => destacar(i, 'tabela')}
          aoApagar={(i) => apagar(i, 'tabela')}
        />
      )}
      {/* No telefone não há lugar ao lado do nome: as referências ficam depois da tabela, que é a equivalente do gráfico. */}
      {telefone ? referencias : null}

      {telefone && ponto ? (
        <FolhaDoPonto
          ponto={ponto}
          acimaDe={idDaEscala}
          formatar={formatar}
          unidade={unidade}
          laudo={paraOLaudo(ponto)}
          confereTambem={confereTambem}
          baixar={baixar}
          aoFechar={fechar}
        />
      ) : null}

      {largura > 0 ? <EntradaDoEixo eixo={figura} alturaDoFio={medidas.ye} xDoFim={faixaDoTempo(largura, arranjo)[1]} /> : null}
    </div>
  )
}

/** Tiques, datas, laboratórios, régua e valores: só desenho, a tabela e os pontos dizem tudo ao leitor de tela. */
function RotulosDoGrafico({ desenho }: { desenho: DesenhoGrande }) {
  return (
    <g aria-hidden="true">
      {desenho.datas.map((data, i) => (
        <g key={i}>
          <path className={css.tique} d={data.tique} />
          {data.data ? (
            <text className={css.data} x={data.data.x} y={data.data.y} textAnchor="middle">
              {data.data.texto}
            </text>
          ) : null}
          {data.laboratorio ? (
            <text className={css.lab} x={data.laboratorio.x} y={data.laboratorio.y} textAnchor="middle">
              {data.laboratorio.texto}
            </text>
          ) : null}
        </g>
      ))}
      {desenho.regua.map((marca) => (
        <g key={marca.valor}>
          <path className={css.tique} d={marca.tique} />
          <text className={css.marca} x={marca.rotulo.x} y={marca.rotulo.y} textAnchor={marca.rotulo.ancora}>
            {marca.rotulo.texto}
          </text>
        </g>
      ))}
      {desenho.unidade ? (
        <text className={css.marca} x={desenho.unidade.x} y={desenho.unidade.y} textAnchor={desenho.unidade.ancora}>
          {desenho.unidade.texto}
        </text>
      ) : null}
      {desenho.pontos.map((p, i) =>
        p.rotulo ? (
          <text key={i} className={css.v} x={p.rotulo.x} y={p.rotulo.y} textAnchor="middle">
            {p.rotulo.texto}
          </text>
        ) : null,
      )}
    </g>
  )
}

/**
 * O ponto e o alvo de 44 px em volta dele (faixa exclusiva quando o vizinho está perto). `destacado`: o ponto em
 * destaque (mouse, teclado ou a linha dele na tabela) acende, sem crescer: crescer e o anel são do escolhido.
 */
function AlvoDoPonto({ ponto, destacado }: { ponto: PontoDoGrafico; destacado: boolean }) {
  const { alvo } = ponto
  return (
    <>
      <rect className={css.alvo} x={alvo.esquerda} y={ponto.y - alvo.raio} width={alvo.direita - alvo.esquerda} height={alvo.raio * 2} />
      <circle className={css.foco} cx={ponto.x} cy={ponto.y} r={alvo.raio - 1} />
      {ponto.escolhido ? (
        <>
          <circle className={css.anel} cx={ponto.x} cy={ponto.y} r={13} />
          <circle className={css.ptAceso} cx={ponto.x} cy={ponto.y} r={8} />
        </>
      ) : (
        <circle className={destacado ? `${css.pt} ${css.ptDestacado}` : css.pt} cx={ponto.x} cy={ponto.y} r={6} />
      )}
    </>
  )
}

// ---------------------------------------------------------------------------------------------
// O resumo ao passar o mouse (computador): a data, o valor com a unidade e o laboratório
// ---------------------------------------------------------------------------------------------

interface PropsDoResumo {
  ponto: PontoDaSerie
  posicao: PontoDoGrafico
  pontos: readonly PontoDoGrafico[]
  largura: number
  /** As medidas do gráfico como foi desenhado (o traço acompanha a janela). */
  medidas: Readonly<MedidasDoGrande>
  formatar: (valor: number) => string
  unidade: string | null
  /**
   * De onde veio o destaque: pelo teclado, o fim diz "Enter" no lugar de "Clique"; pela linha da tabela, não diz nada
   * (a linha não abre o valor: quem abre é o ponto).
   */
  origem: OrigemDoDestaque
}

/** Tamanho do resumo antes da primeira medida: quatro linhas curtas. */
const RESUMO_ANTES_DE_MEDIR = { largura: 196, altura: 104 }

/**
 * O resumo curto do ponto, ao lado dele, sem cobrir o valor de outro ponto. Só desenho para quem vê: o leitor de
 * tela ouve o mesmo no nome do ponto. Não interpreta nada: data, número, unidade, laboratório.
 */
function ResumoDoPonto({ ponto, posicao, pontos, largura, medidas, formatar, unidade, origem }: PropsDoResumo) {
  const caixa = useRef<HTMLDivElement | null>(null)
  const [tamanho, setTamanho] = useState(RESUMO_ANTES_DE_MEDIR)
  const laboratorio = laboratorioCurto(ponto.laboratorio)
  const dica = origem === 'teclado' ? GRAFICO.verMaisComOTeclado : origem === 'mouse' ? GRAFICO.verMaisComOMouse : null
  useLayoutEffect(() => {
    const no = caixa.current
    if (!no) return
    const medido = { largura: no.offsetWidth, altura: no.offsetHeight }
    setTamanho((antes) => (antes.largura === medido.largura && antes.altura === medido.altura ? antes : medido))
  }, [ponto, dica])
  const lugar = lugarDoResumo({
    ponto: posicao,
    pontos,
    larguraDoResumo: tamanho.largura,
    alturaDoResumo: tamanho.altura,
    minimo: 104,
    maximo: largura - 8,
    topoMinimo: 0,
    // Acima do eixo do tempo: as datas e os laboratórios embaixo dele ficam à vista.
    base: medidas.ye - 6,
    letraDoValor: medidas.letraDoValor,
  })
  return (
    <div
      ref={caixa}
      className={`${css.resumo} ${comum.entra}`}
      style={{ left: lugar.esquerda, top: lugar.topo }}
      aria-hidden="true"
      data-resumo-do-ponto=""
    >
      <span className={css.rData}>{dataCurta(ponto.dataColeta)}</span>
      <span className={css.rValor}>
        {formatar(ponto.valor)}
        {unidade ? <span className={css.rUnidade}> {unidade}</span> : null}
      </span>
      {laboratorio ? <span className={css.rLab}>{laboratorio}</span> : null}
      {dica ? <span className={css.rDica}>{dica}</span> : null}
    </div>
  )
}

// ---------------------------------------------------------------------------------------------
// O valor escolhido: balão no computador, folha de baixo no telefone
// ---------------------------------------------------------------------------------------------

interface PropsDoValor {
  ponto: PontoDaSerie
  formatar: (valor: number) => string
  unidade: string | null
  laudo: string | null
  confereTambem: boolean
  baixar: ControleDoBaixar
  aoFechar: () => void
}

/** Valor, laboratório, referência impressa e quem enviou: o miolo do balão e da folha. */
function MioloDoValor({ ponto, formatar, unidade, confereTambem, telefone }: Omit<PropsDoValor, 'laudo' | 'baixar' | 'aoFechar'> & { telefone: boolean }) {
  const valor = (
    <p className={css.bVal}>
      <span className={css.redonda}>{formatar(ponto.valor)}</span>
      {unidade ? <span className={css.un}>{unidade}</span> : null}
    </p>
  )
  const linhas = (
    <>
      {ponto.laboratorio ? <p className={css.bLinha}>{ponto.laboratorio}</p> : null}
      <p className={css.bLinha}>{GRAFICO.referenciaNoLaudo(ponto.referencia)}</p>
    </>
  )
  if (telefone) {
    return (
      <>
        {valor}
        {linhas}
        <p className={`${css.bLinha} ${css.quemT}`}>{quemEnviouFrase(ponto, confereTambem)}</p>
      </>
    )
  }
  return (
    <>
      <div className={css.bMeio}>
        {valor}
        <div>{linhas}</div>
      </div>
      <p className={css.bTexto}>{quemEnviouFrase(ponto, confereTambem)}</p>
    </>
  )
}

function AcoesDoValor({ ponto, laudo, baixar, telefone }: { ponto: PontoDaSerie; laudo: string | null; baixar: ControleDoBaixar; telefone: boolean }) {
  const conferindo = baixar.fase === 'conferindo' || baixar.fase === 'pedindo'
  return (
    <>
      {/* Quem não pode abrir a página lê por que, no lugar do botão: nada some sem explicação. */}
      {laudo ? null : <p className={css.semLaudo}>{GRAFICO.laudoNaoAbre}</p>}
      {laudo || ponto.podeBaixar ? (
        <div className={telefone ? css.fpAcoes : css.bAcoes}>
          {laudo ? (
            <LinkBotao to={laudo} alto={telefone}>
              {GRAFICO.verOLaudo}
            </LinkBotao>
          ) : null}
          {ponto.podeBaixar ? (
            <Botao
              variante={laudo ? 'contorno' : 'principal'}
              alto={telefone}
              carregando={conferindo}
              textoCarregando={BAIXAR.conferindo}
              onClick={() => baixar.comecar({ tipo: 'laudo', documentId: ponto.documentId })}
            >
              {GRAFICO.baixarOLaudo}
            </Botao>
          ) : null}
        </div>
      ) : null}
      {baixar.fase === 'baixado' ? (
        <p className={css.baixado} role="status">
          <strong>{BAIXAR.baixadoTitulo}</strong> {BAIXAR.baixado}
        </p>
      ) : null}
    </>
  )
}

interface PropsDoBalao extends PropsDoValor {
  /** O x do ponto, para o traço que prende o balão. */
  x: number
  lugar: LugarDoBalao
  larguraDoBalao: number
  alturaDaFigura: number
  /** A altura medida do balão (a que a tela usou para escolher o lado). */
  altura: number
  /** A altura medida do balão, para a tela decidir se ele cabe em cima do ponto. */
  aoMedir: (altura: number) => void
  pontosDoGrafico: (SVGGElement | null)[]
}

/** Altura do balão antes da primeira medida (o do valor; o do código é mais alto e se acerta na medida). */
const ALTURA_INICIAL_DO_BALAO = 220

/** 480 px; 520 quando a frase de quem enviou é longa; 600 no download (maquete: ponto-c, ponto-familia-c, baixar-c). */
function larguraDoBalaoPara(ponto: PontoDaSerie, noBaixar: boolean, confereTambem: boolean, largura: number): number {
  const desejada = noBaixar ? 600 : quemEnviouFrase(ponto, confereTambem).length > 40 ? 520 : 480
  return Math.min(desejada, largura - 144)
}

function Balao({
  ponto,
  x,
  lugar,
  larguraDoBalao,
  alturaDaFigura,
  altura,
  aoMedir,
  laudo,
  baixar,
  aoFechar,
  pontosDoGrafico,
  ...valor
}: PropsDoBalao) {
  const idDoTitulo = useId()
  const folha = useRef<HTMLElement | null>(null)
  const noBaixar = mostraOBaixar(baixar.fase)
  const data = dataCurta(ponto.dataColeta)

  useLayoutEffect(() => {
    const no = folha.current
    if (!no) return
    const medir = () => aoMedir(no.offsetHeight)
    medir()
    const observador = new ResizeObserver(medir)
    observador.observe(no)
    return () => observador.disconnect()
  }, [aoMedir])

  // Ao abrir (e ao trocar entre o valor e o download), o foco entra no balão; o código pega o foco sozinho.
  const fase = noBaixar ? baixar.fase : 'valor'
  useEffect(() => {
    const no = folha.current
    if (!no) return
    // Aberto pela tabela, o balão pode estar fora da tela: ela rola só o necessário para mostrá-lo inteiro.
    no.scrollIntoView({ block: 'nearest' })
    if (fase !== 'codigo') no.focus({ preventScroll: true })
  }, [ponto.documentId, ponto.dataColeta, fase])

  // Medido, o balão pode mudar de lugar (desce quando em cima não cabe; cresce com o código do dia): ele continua
  // inteiro à vista. Rolar a página não muda nada disto, e o balão não puxa a página de volta.
  useEffect(() => {
    folha.current?.scrollIntoView({ block: 'nearest' })
  }, [lugar.lado, lugar.y, altura])

  // Esc fecha; um clique fora do balão e fora dos pontos também.
  useEffect(() => {
    const aoTeclar = (evento: globalThis.KeyboardEvent) => {
      if (evento.key === 'Escape') aoFechar()
    }
    const aoApertar = (evento: PointerEvent) => {
      const alvo = evento.target as Node | null
      if (!alvo || folha.current?.contains(alvo)) return
      if (pontosDoGrafico.some((g) => g?.contains(alvo))) return
      if (alvo instanceof Element && alvo.closest('[data-abre-o-valor]')) return
      aoFechar()
    }
    document.addEventListener('keydown', aoTeclar)
    document.addEventListener('pointerdown', aoApertar)
    return () => {
      document.removeEventListener('keydown', aoTeclar)
      document.removeEventListener('pointerdown', aoApertar)
    }
  }, [aoFechar, pontosDoGrafico])

  let miolo: ReactNode
  if (noBaixar) {
    miolo = (
      <ConteudoDoBaixar controle={baixar} data={data} laudo={laudo} telefone={false} idDoTitulo={idDoTitulo} aoVoltar={baixar.parar} />
    )
  } else {
    miolo = (
      <>
        <div className={css.bTopo}>
          <h3 className={css.redonda} id={idDoTitulo}>
            {data}
          </h3>
          <Botao variante="neutro" onClick={aoFechar} aria-label={GRAFICO.fecharOValor(data)}>
            {ACOES.fechar}
          </Botao>
        </div>
        <MioloDoValor ponto={ponto} telefone={false} {...valor} />
        <AcoesDoValor ponto={ponto} laudo={laudo} baixar={baixar} telefone={false} />
      </>
    )
  }

  return (
    <>
      <span
        className={`${css.ligacao} ${comum.entra}`}
        style={{ left: x - 0.5, top: lugar.ligacao[0], height: Math.max(0, lugar.ligacao[1] - lugar.ligacao[0]) }}
        aria-hidden="true"
      />
      <Folha
        nova
        ref={folha}
        className={`${css.balao} ${comum.entra}`}
        role="dialog"
        aria-labelledby={idDoTitulo}
        tabIndex={-1}
        style={{
          left: lugar.esquerda,
          width: larguraDoBalao,
          // Em cima, o balão cresce para cima a partir do pé; embaixo, para baixo a partir do alto.
          ...(lugar.lado === 'acima' ? { bottom: alturaDaFigura - lugar.y } : { top: lugar.y }),
        }}
      >
        {miolo}
      </Folha>
    </>
  )
}

/**
 * No telefone, o valor abre numa folha presa ao pé, por cima da doca; ela prende o foco, e "Fechar" o devolve.
 * `acimaDe`: o id do que tem de ficar inteiro acima da folha (a frase da escala, logo embaixo do gráfico).
 */
function FolhaDoPonto({ ponto, laudo, baixar, aoFechar, acimaDe, ...valor }: PropsDoValor & { acimaDe: string }) {
  const dialogo = useRef<HTMLDialogElement | null>(null)
  const idDoTitulo = useId()
  const data = dataCurta(ponto.dataColeta)
  const aoFecharAtual = useRef(aoFechar)
  aoFecharAtual.current = aoFechar

  useEffect(() => {
    const no = dialogo.current
    if (!no) return
    if (!no.open) no.showModal()
    const aoCancelar = (evento: Event) => {
      evento.preventDefault()
      aoFecharAtual.current()
    }
    no.addEventListener('cancel', aoCancelar)
    return () => {
      no.removeEventListener('cancel', aoCancelar)
      if (no.open) no.close()
    }
  }, [])

  // O gráfico que a folha explica fica inteiro acima dela, sem a borda cortar uma linha no meio: a página rola o
  // necessário quando a folha abre e quando ela cresce (o código do dia).
  useEffect(() => {
    const no = dialogo.current
    const alvo = document.getElementById(acimaDe)
    if (!no || !alvo || typeof ResizeObserver === 'undefined') return
    const ajustar = () => {
      const sobra = alvo.getBoundingClientRect().bottom - (window.innerHeight - no.offsetHeight) + 8
      if (sobra > 0) window.scrollBy({ top: sobra })
    }
    ajustar()
    const observador = new ResizeObserver(ajustar)
    observador.observe(no)
    return () => observador.disconnect()
  }, [acimaDe])

  const noBaixar = mostraOBaixar(baixar.fase)
  // O véu é transparente e o gráfico continua à vista: tocar nele, fora da folha, fecha (como o clique fora do balão
  // no computador). O toque no véu chega ao próprio dialog, fora da caixa dele.
  const aoTocar = (evento: MouseEvent<HTMLDialogElement>) => {
    if (evento.target !== evento.currentTarget) return
    const caixa = evento.currentTarget.getBoundingClientRect()
    const dentro =
      evento.clientX >= caixa.left && evento.clientX <= caixa.right && evento.clientY >= caixa.top && evento.clientY <= caixa.bottom
    if (!dentro) aoFechar()
  }
  return (
    <dialog ref={dialogo} className={css.folhaDoPonto} aria-labelledby={idDoTitulo} onClick={aoTocar}>
      {noBaixar ? (
        <ConteudoDoBaixar controle={baixar} data={data} laudo={laudo} telefone idDoTitulo={idDoTitulo} aoVoltar={baixar.parar} />
      ) : (
        <>
          <div className={css.fpTopo}>
            <h3 className={css.redonda} id={idDoTitulo}>
              {data}
            </h3>
            <Botao variante="neutro" onClick={aoFechar} aria-label={GRAFICO.fecharOValor(data)}>
              {ACOES.fechar}
            </Botao>
          </div>
          <MioloDoValor ponto={ponto} telefone {...valor} />
          <AcoesDoValor ponto={ponto} laudo={laudo} baixar={baixar} telefone />
        </>
      )}
    </dialog>
  )
}

// ---------------------------------------------------------------------------------------------
// As referências impressas e a tabela
// ---------------------------------------------------------------------------------------------

/** Cada referência como o laudo imprimiu, com os laboratórios e as datas que a trouxeram. A tela não escolhe uma. */
function ReferenciasImpressas({ serie, ref, atras }: { serie: Serie; ref?: Ref<HTMLElement>; atras: boolean }) {
  const id = useId()
  const grupos = serie.referencias.map((referencia) => {
    const deste = serie.pontos.filter((p) => p.referencia === referencia)
    const laboratorios = [...new Set(deste.map((p) => p.laboratorio).filter((l): l is string => l !== null))]
    return { referencia, laboratorios, datas: deste.map((p) => dataCurta(p.dataColeta)) }
  })
  return (
    <Folha
      como="section"
      ref={ref}
      // Com o balão aberto em cima dela, a caixa some: o balão diz a referência daquele laudo, e nada fica cortado.
      className={[css.referencias, atras ? css.atrasDoBalao : null].filter(Boolean).join(' ')}
      aria-labelledby={id}
    >
      <h3 className={css.redonda} id={id}>
        {GRAFICO.referencias}
      </h3>
      <div className={css.referenciasPar}>
        {grupos.map((g) => (
          <div key={g.referencia}>
            {g.laboratorios.map((l) => (
              <p key={l} className={css.rlNome}>
                {l}
              </p>
            ))}
            <p className={css.meta}>{GRAFICO.laudosDe(g.datas)}</p>
            <p className={css.rlTexto}>{g.referencia}</p>
          </div>
        ))}
      </div>
      <p className={css.meta}>{GRAFICO.referenciasNota(serie.unidade)}</p>
    </Folha>
  )
}

/**
 * A tabela equivalente ao gráfico. A linha e o ponto são a mesma coleta: o mouse ou o foco numa linha acende o ponto
 * dela e mostra o resumo, e a linha do valor aberto no balão fica marcada. Assim a médica lê a tabela e acha o ponto,
 * sem contar posições. Nada interpreta o valor: é só "este é aquele".
 */
function Tabela({
  serie,
  formatar,
  paraOLaudo,
  aoBaixar,
  aberto,
  aoDestacar,
  aoApagar,
}: {
  serie: Serie
  formatar: (valor: number) => string
  paraOLaudo: (ponto: PontoDaSerie) => string | null
  aoBaixar: (indice: number) => void
  /** O ponto aberto no balão. */
  aberto: number | null
  aoDestacar: (indice: number) => void
  aoApagar: (indice: number) => void
}) {
  const id = useId()
  return (
    <section className={css.tabSec} aria-labelledby={id}>
      <h3 className={css.redonda} id={id}>
        {GRAFICO.tabela(serie.pontos.length)}
      </h3>
      <Folha className={css.tabela}>
        <table>
          <thead>
            <tr>
              <th scope="col">{GRAFICO.colunas.data}</th>
              <th scope="col" className={css.d}>
                {GRAFICO.colunas.valor(serie.unidade)}
              </th>
              <th scope="col">{GRAFICO.colunas.laboratorio}</th>
              <th scope="col">{GRAFICO.colunas.referencia}</th>
              <th scope="col">{GRAFICO.colunas.enviadoPor}</th>
              <th scope="col">{GRAFICO.colunas.laudo}</th>
            </tr>
          </thead>
          <tbody>
            {serie.pontos.map((ponto, i) => {
              const data = dataCurta(ponto.dataColeta)
              const laudo = paraOLaudo(ponto)
              const nota = notaDoEnvio(ponto)
              return (
                <tr
                  key={`${ponto.documentId}-${i}`}
                  aria-current={aberto === i ? 'true' : undefined}
                  onPointerEnter={(evento) => {
                    if (evento.pointerType === 'mouse') aoDestacar(i)
                  }}
                  onPointerLeave={(evento) => {
                    if (evento.pointerType === 'mouse') aoApagar(i)
                  }}
                  onFocus={() => aoDestacar(i)}
                  onBlur={() => aoApagar(i)}
                >
                  <th scope="row">{data}</th>
                  <td className={css.d}>{formatar(ponto.valor)}</td>
                  <td>{ponto.laboratorio ?? ''}</td>
                  <td>{ponto.referencia ?? GRAFICO.semReferencia}</td>
                  <td>
                    {enviadoPorCurto(ponto)}
                    {nota ? <span className={css.nota}>{nota}</span> : null}
                  </td>
                  <td className={css.acoesDaLinha}>
                    {laudo ? (
                      <Link className={css.acaoDaLinha} to={laudo} aria-label={GRAFICO.verOLaudoDe(data)}>
                        {GRAFICO.verOLaudo}
                      </Link>
                    ) : (
                      <span className={css.semLaudoNaLinha}>{GRAFICO.laudoNaoAbreNaTabela}</span>
                    )}
                    {ponto.podeBaixar ? (
                      <button
                        type="button"
                        className={css.acaoDaLinha}
                        data-abre-o-valor=""
                        aria-label={GRAFICO.baixarOLaudoDe(data)}
                        onClick={() => aoBaixar(i)}
                      >
                        {GRAFICO.baixarOLaudo}
                      </button>
                    ) : null}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </Folha>
    </section>
  )
}

function TabelaDoTelefone({
  serie,
  formatar,
  aoAbrir,
}: {
  serie: Serie
  formatar: (valor: number) => string
  aoAbrir: (indice: number) => void
}) {
  const id = useId()
  return (
    <section className={css.tabT} aria-labelledby={id}>
      <h3 id={id}>
        {GRAFICO.tabelaTelefone(serie.pontos.length)} <span>{GRAFICO.toqueNumaLinha}</span>
      </h3>
      <ul>
        {serie.pontos.map((ponto, i) => {
          const data = dataCurta(ponto.dataColeta)
          const valor = `${formatar(ponto.valor)}${serie.unidade ? ` ${serie.unidade}` : ''}`
          return (
            <li key={`${ponto.documentId}-${i}`}>
              <button type="button" className={css.linhaPt} data-abre="" aria-haspopup="dialog" onClick={() => aoAbrir(i)}>
                {/* O nome do botão é o texto que se vê, com o que ele faz na frente, só para o leitor de tela. */}
                <span className={css.soLeitor}>{GRAFICO.abrirOValor} </span>
                <span data-nome="">{data}</span> <span className={css.c2}>{valor}</span>{' '}
                {ponto.laboratorio ? <span className={css.c3}>{ponto.laboratorio}</span> : null}
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
