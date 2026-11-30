// Exames: a lista (maquetes/40-exames.html, quadros lista-c, lista-t, aguardando-c, vazio-c, vazio-t, lista-hoje-c).
// O que a médica mais quer: ver o gráfico de todos os exames de uma vez, em vez de abrir laudo por laudo. Uma
// leitura só (GET /exams) traz os pontos de todos os exames; no back que não manda os pontos, a lista busca a série
// de cada exame. O fio desce da pipa, dobra e vira o eixo do tempo comum aos gráficos pequenos. Só valor conferido
// entra; nada interpreta valor.
import { useEffect, useId, useMemo, useState, type PointerEvent } from 'react'
import { Link } from 'react-router'
import { useExamesComPontos, useLinhaDoTempo } from '../../api/consultas.ts'
import type { ExameDaLista, Registro } from '../../api/modelos.ts'
import {
  desenharPequeno,
  faixaDoTempo,
  marcasDeAno,
  tempoDosExames,
  type DesenhoPequeno,
  type MarcaDeAno,
  type TempoDosExames,
} from '../../dominio/curva/grafico.ts'
import { useLargura } from '../../dominio/curva/medir.ts'
import { dataCurta, hojeIso, isoLocal } from '../../dominio/formatar.ts'
import { useArranjo, type Arranjo } from '../../estilo/arranjo.ts'
import comum from '../../estilo/comum.module.css'
import { Carregando } from '../../moldura/Carregando.tsx'
import { useCriancaDaRota } from '../../moldura/Sessao.tsx'
import { useAjustarTopo, useFioDaCasa } from '../../moldura/topoDaCasa.ts'
import { ACOES } from '../../textos/comuns.ts'
import { Botao, Fio, FioItem, Folha, LinkBotao, Selo } from '../../ui/index.ts'
import { EntradaDoEixo } from './EntradaDoEixo.tsx'
import { FalhaNaBusca } from '../../moldura/FalhaNaBusca.tsx'
import css from './exames.module.css'
import { aindaNaoConfirmado } from './regras.ts'
import { AVISO_DO_LAUDO, EXAMES, FALHA, VAZIO, valorDoExame } from './textos.ts'

/** Onde o fio corre dentro do eixo do tempo, e a linha de base dos anos (maquete: 38 e 30; 34 e 25 no telefone). */
const EIXO: Record<Arranjo, { altura: number; fio: number; texto: number; tiqueAcima: number }> = {
  computador: { altura: 46, fio: 38, texto: 30, tiqueAcima: 22 },
  telefone: { altura: 42, fio: 34, texto: 25, tiqueAcima: 18 },
}

export default function Exames() {
  const { crianca } = useCriancaDaRota()
  const childId = crianca?.id ?? ''
  // No back que não manda os pontos em /exams, as séries chegam uma a uma: a lista espera todas para não trocar de
  // cara no meio. Se alguma não vier, fica a tabela, com o gráfico a um clique.
  const { exames, lista: comPontos, buscando, faltou } = useExamesComPontos(childId)
  const telefone = useArranjo() === 'telefone'
  // O laudo que espera quem usa só pede a linha do tempo quando a lista de crianças diz que há algum (ou não diz).
  const procurarAviso = crianca?.laudosAConferir !== 0
  const [achados, setAchados] = useState<Registro[]>([])
  const avisos = procurarAviso && comPontos && comPontos.length > 0 && comPontos.every((e) => e.pontos !== null) ? achados : []

  // Havendo laudo esperando, o principal é "Conferir"; na falha, "Tentar de novo". Aí "Enviar documento" da doca
  // fica de contorno.
  const outroPrincipal = avisos.length > 0 || exames.isError
  useAjustarTopo({ ...(telefone ? { apoio: EXAMES.titulo } : {}), ...(outroPrincipal ? { enviar: 'contorno' as const } : {}) })

  const procura = procurarAviso && childId ? <ProcurarAvisos childId={childId} aoAchar={setAchados} /> : null

  if (exames.isPending || (buscando && !faltou)) {
    return (
      <>
        {procura}
        <Carregando texto={EXAMES.buscando} />
      </>
    )
  }
  if (exames.isError) {
    return (
      <FalhaNaBusca
        titulo={FALHA.lista}
        nivel="h3"
        erro={exames.error}
        aoTentarDeNovo={() => void exames.refetch()}
        tentando={exames.isFetching}
        classeDaTela={css.tela}
        classeDoFio={css.fioReto}
        cabecalho={
          <>
            <div className={css.cab}>
              <h2 className={css.redonda}>{EXAMES.titulo}</h2>
            </div>
            <div className={css.antesDoFio} />
          </>
        }
      />
    )
  }

  const lista = comPontos ?? exames.data
  const podeEnviar = crianca?.pode.enviarDocumento ?? false
  if (lista.length === 0) return <Vazio childId={childId} podeEnviar={podeEnviar} />
  // Só quando a série de algum exame não veio: a tabela com o último valor, e o gráfico abre a um clique.
  if (lista.some((e) => e.pontos === null)) return <ListaDeHoje exames={lista} childId={childId} />
  return (
    <>
      {procura}
      <Lista exames={lista} childId={childId} avisos={avisos} />
    </>
  )
}

/**
 * Busca na linha do tempo os laudos de quem usa que ainda não foram confirmados (os valores deles ainda não estão
 * aqui). Cada leitura da linha do tempo vira uma linha no registro de acessos que a família vê: por isso ela não é
 * lida quando a lista de crianças diz que nenhum laudo espera (zero). Quando o back não manda o número (os dois backs
 * vivos), ela é lida: sem isso, o aviso nunca apareceria.
 */
function ProcurarAvisos({ childId, aoAchar }: { childId: string; aoAchar: (registros: Registro[]) => void }) {
  const linha = useLinhaDoTempo(childId)
  const daVez = useMemo(() => (linha.data?.registros ?? []).filter(aindaNaoConfirmado), [linha.data])
  useEffect(() => aoAchar(daVez), [daVez, aoAchar])
  return null
}

function paraOExame(childId: string, exameId: string): string {
  return `/c/${childId}/exames/${encodeURIComponent(exameId)}`
}

function formatador(exame: ExameDaLista): (valor: number) => string {
  return (valor) => valorDoExame(valor, exame.casasDecimais)
}

// ---------------------------------------------------------------------------------------------
// A lista: o fio vira o eixo do tempo
// ---------------------------------------------------------------------------------------------

function Lista({ exames, childId, avisos }: { exames: ExameDaLista[]; childId: string; avisos: Registro[] }) {
  const arranjo = useArranjo()
  const telefone = arranjo === 'telefone'
  const [medir, largura] = useLargura<HTMLDivElement>()
  const [eixo, setEixo] = useState<HTMLDivElement | null>(null)
  const [pontoDoAviso, setPontoDoAviso] = useState<HTMLElement | null>(null)
  const idDoUm = useId()

  const comGrafico = exames.filter((e) => (e.pontos?.length ?? 0) >= 2)
  const comUm = exames.filter((e) => (e.pontos?.length ?? 0) === 1)
  const datas = useMemo(() => exames.flatMap((e) => (e.pontos ?? []).map((p) => p.dataColeta)), [exames])
  const tempo = useMemo(() => (largura > 0 ? tempoDosExames(datas, largura, arranjo) : null), [datas, largura, arranjo])
  const medidas = EIXO[arranjo]
  const anos = useMemo(() => (tempo ? marcasDeAno(tempo, arranjo, medidas.texto) : []), [tempo, arranjo, medidas.texto])
  const viradas = anos.filter((a) => a.virada).map((a) => a.x)
  const aviso = avisos[0] ?? null

  if (comGrafico.length === 0) return <SoComUmValor exames={comUm} childId={childId} />

  return (
    <div className={css.tela} ref={medir}>
      {aviso ? <AvisoDoLaudo registro={aviso} outros={avisos.length - 1} childId={childId} aoMedir={setPontoDoAviso} /> : null}
      <div className={css.cab}>
        <h2 className={css.redonda}>{telefone ? EXAMES.titulo : EXAMES.comMaisDeUm}</h2>
        <p>{telefone ? EXAMES.comMaisDeUmTelefone(comGrafico.length) : EXAMES.comMaisDeUmApoio(comGrafico.length)}</p>
      </div>
      <div className={css.partitura}>
        <div className={css.eixo} ref={setEixo}>
          {tempo ? <AnosNoEixo anos={anos} largura={largura} arranjo={arranjo} /> : null}
        </div>
        {!telefone ? viradas.map((x) => <span key={x} className={css.anoTraco} style={{ left: x - 0.5 }} aria-hidden="true" />) : null}
        <ul className={css.linhas}>
          {comGrafico.map((exame) => (
            <LinhaDoExame key={exame.id} exame={exame} childId={childId} tempo={tempo} largura={largura} arranjo={arranjo} viradas={viradas} />
          ))}
          {telefone && comUm.length > 0 ? <ComUmValorTelefone exames={comUm} childId={childId} id={idDoUm} /> : null}
        </ul>
      </div>
      {!telefone && comUm.length > 0 ? <ComUmValor exames={comUm} childId={childId} /> : null}
      {largura > 0 ? (
        <EntradaDoEixo
          eixo={eixo}
          alturaDoFio={medidas.fio}
          xDoFim={faixaDoTempo(largura, arranjo)[1]}
          pausa={aviso ? { elemento: pontoDoAviso, py: telefone ? 25 : 34 } : null}
        />
      ) : null}
    </div>
  )
}

function AnosNoEixo({ anos, largura, arranjo }: { anos: MarcaDeAno[]; largura: number; arranjo: Arranjo }) {
  const m = EIXO[arranjo]
  return (
    <svg width={largura} height={m.altura} viewBox={`0 0 ${largura} ${m.altura}`} aria-hidden="true" focusable="false">
      {anos.map((ano) => (
        <g key={ano.ano}>
          {ano.virada ? <path className={css.marcaDoAno} d={`M${ano.x} ${m.fio - m.tiqueAcima}V${m.fio + 6}`} /> : null}
          {ano.rotulo ? (
            <text className={css.ano} x={ano.rotulo.x} y={ano.rotulo.y}>
              {ano.rotulo.texto}
            </text>
          ) : null}
        </g>
      ))}
      {arranjo === 'computador' ? (
        <text className={css.coluna} x={largura - 192} y={m.texto}>
          {EXAMES.ultimoValor}
        </text>
      ) : null}
    </svg>
  )
}

interface PropsDaLinha {
  exame: ExameDaLista
  childId: string
  tempo: TempoDosExames | null
  largura: number
  arranjo: Arranjo
  viradas: number[]
}

/** Até onde o mouse pode estar de um ponto do gráfico pequeno para mostrar o resumo dele. */
const PERTO_DO_PONTO = 16

function LinhaDoExame({ exame, childId, tempo, largura, arranjo, viradas }: PropsDaLinha) {
  const formatar = formatador(exame)
  const pontos = exame.pontos
  const casas = exame.casasDecimais
  const desenho = useMemo(
    () => (tempo && pontos ? desenharPequeno(pontos, tempo, arranjo, (valor) => valorDoExame(valor, casas)) : null),
    [tempo, pontos, arranjo, casas],
  )
  // O ponto sob o mouse (só no computador): data e valor, nada mais. O clique na linha continua abrindo o gráfico.
  const [sobre, setSobre] = useState<number | null>(null)
  const aoMover = (evento: PointerEvent<HTMLLIElement>) => {
    if (evento.pointerType !== 'mouse' || !desenho) return
    const svg = evento.currentTarget.querySelector('svg')
    if (!svg) return
    const caixa = svg.getBoundingClientRect()
    const x = evento.clientX - caixa.left
    const y = evento.clientY - caixa.top
    let perto: number | null = null
    let menor = PERTO_DO_PONTO
    desenho.pontos.forEach((p, i) => {
      const distancia = Math.hypot(p.x - x, p.y - y)
      if (distancia <= menor) {
        menor = distancia
        perto = i
      }
    })
    setSobre(perto)
  }
  const ultimo = (
    <p className={css.ultValor}>
      <span className={css.soLeitor}>{EXAMES.ultimoValorLeitor}</span>
      <span className={css.redonda}>{formatar(exame.ultimo.valor)}</span>
      {exame.unidade ? <span className={css.un}>{exame.unidade}</span> : null}
    </p>
  )
  const grafico = desenho ? (
    <GraficoPequeno exame={exame} desenho={desenho} largura={largura} arranjo={arranjo} viradas={viradas} aceso={sobre} />
  ) : null
  const link = (
    <Link to={paraOExame(childId, exame.id)} data-abre="">
      {exame.nome}
    </Link>
  )

  if (arranjo === 'telefone') {
    return (
      <li className={css.linha}>
        <div className={css.topoDaLinha}>
          <h3>{link}</h3>
          {ultimo}
        </div>
        <p className={css.dataDaLinha}>
          <span className={css.soLeitor}>{EXAMES.coletaDoUltimo}</span>
          {dataCurta(exame.ultimo.dataColeta)}
        </p>
        {grafico}
      </li>
    )
  }
  return (
    <li className={css.linha} onPointerMove={aoMover} onPointerLeave={() => setSobre(null)}>
      <div className={css.nome}>
        <h3 className={css.redonda}>{link}</h3>
        <p className={css.meta}>{EXAMES.valores(exame.coletas ?? exame.pontos?.length ?? 0, exame.unidade)}</p>
      </div>
      {grafico}
      {desenho && sobre !== null ? <ResumoPequeno desenho={desenho} indice={sobre} formatar={formatar} unidade={exame.unidade} /> : null}
      <div className={css.ult}>
        {ultimo}
        <p className={css.meta}>{dataCurta(exame.ultimo.dataColeta)}</p>
      </div>
    </li>
  )
}

/** Largura do resumo pequeno, para escolher o lado: "12/08/2024" e "323.000 /mm³" cabem. */
const LARGURA_DO_RESUMO_PEQUENO = 132
/** Duas linhas (18 e 22 px), o respiro e a borda. */
const ALTURA_DO_RESUMO_PEQUENO = 54
/** O svg do gráfico pequeno começa 88 px antes da linha (ele tem o x da tela). */
const SVG_ANTES_DA_LINHA = 88

/**
 * Data e valor do ponto sob o mouse, ao lado dele: à direita quando cabe antes do próximo ponto, senão à esquerda,
 * senão em cima. Só desenho (o gráfico já diz todos os valores ao leitor de tela) e não pega o clique.
 */
function ResumoPequeno({ desenho, indice, formatar, unidade }: { desenho: DesenhoPequeno; indice: number; formatar: (valor: number) => string; unidade: string | null }) {
  const ponto = desenho.pontos[indice]
  if (!ponto) return null
  const anterior = desenho.pontos[indice - 1]
  const proximo = desenho.pontos[indice + 1]
  const folga = LARGURA_DO_RESUMO_PEQUENO + 28
  const x = ponto.x - SVG_ANTES_DA_LINHA
  // O valor escrito do ponto (em cima ou embaixo dele) fica à vista: o resumo desce ou sobe para o outro lado.
  const valorEscrito = desenho.rotulos.find((r) => r.ancora === 'middle' && Math.abs(r.x - ponto.x) < 0.5)
  const topo = !valorEscrito ? ponto.y - ALTURA_DO_RESUMO_PEQUENO / 2 : valorEscrito.y < ponto.y ? ponto.y - 6 : ponto.y - ALTURA_DO_RESUMO_PEQUENO + 6
  // O primeiro valor fica escrito à esquerda do ponto: o resumo dele vai para a direita.
  const cabeADireita = proximo ? proximo.x - ponto.x > folga : false
  const cabeAEsquerda = anterior ? ponto.x - anterior.x > folga : indice > 0
  const estilo = cabeADireita || indice === 0
    ? { left: x + 12, top: topo }
    : cabeAEsquerda
      ? { left: x - 12 - LARGURA_DO_RESUMO_PEQUENO, top: topo }
      : { left: x - LARGURA_DO_RESUMO_PEQUENO / 2, top: ponto.y - ALTURA_DO_RESUMO_PEQUENO - 14 }
  return (
    <span
      className={`${css.resumoPequeno} ${comum.entra}`}
      style={{ ...estilo, minWidth: LARGURA_DO_RESUMO_PEQUENO }}
      aria-hidden="true"
      data-resumo-do-ponto=""
    >
      <span className={css.rpData}>{dataCurta(ponto.dataColeta)}</span>
      <span className={css.rpValor}>
        {formatar(ponto.valor)}
        {unidade ? <span className={css.un}> {unidade}</span> : null}
      </span>
    </span>
  )
}

interface PropsDoGraficoPequeno {
  exame: ExameDaLista
  desenho: DesenhoPequeno
  largura: number
  arranjo: Arranjo
  viradas: number[]
  /** O ponto sob o mouse: acende, o mesmo do resumo. */
  aceso: number | null
}

/**
 * O gráfico pequeno de uma linha, pendurado no eixo do tempo nas mesmas datas. No computador cobre a linha
 * inteira; no telefone, só a faixa embaixo do nome (de y 36 a 100 da linha), por onde passa o traço do ano.
 * As chaves são a posição na lista: duas coletas no mesmo dia, com o mesmo valor, caem no mesmo lugar.
 */
function GraficoPequeno({ exame, desenho, largura, arranjo, viradas, aceso }: PropsDoGraficoPequeno) {
  const formatar = formatador(exame)
  const telefone = arranjo === 'telefone'
  const descricao = EXAMES.graficoPequeno(
    exame.nome,
    exame.unidade,
    desenho.pontos.map((p) => `${formatar(p.valor)} em ${dataCurta(p.dataColeta)}`).join(', '),
  )
  return (
    <svg
      className={css.mini}
      width={largura}
      height={telefone ? 64 : 100}
      viewBox={telefone ? `0 36 ${largura} 64` : `0 0 ${largura} 100`}
      role="img"
      aria-label={descricao}
    >
      {telefone ? viradas.map((x) => <path key={x} className={css.anoNaLinha} d={`M${x} 36V100`} />) : null}
      {desenho.trechos.map((d, i) => (
        <path key={i} className={css.trecho} d={d} />
      ))}
      {desenho.pontos.map((p, i) => (
        <circle key={i} className={i === aceso ? `${css.pt} ${css.ptAceso}` : css.pt} cx={p.x} cy={p.y} r={5} />
      ))}
      {desenho.rotulos.map((r, i) => (
        <text key={i} className={css.v} x={r.x} y={r.y} textAnchor={r.ancora}>
          {r.texto}
        </text>
      ))}
    </svg>
  )
}

// ---------------------------------------------------------------------------------------------
// Com um valor só
// ---------------------------------------------------------------------------------------------

function ComUmValor({ exames, childId }: { exames: ExameDaLista[]; childId: string }) {
  const id = useId()
  const linhas = Math.ceil(exames.length / 2)
  return (
    <section className={css.umSec} aria-labelledby={id}>
      <div className={css.umCab}>
        <h2 className={css.redonda} id={id}>
          {EXAMES.comUmSo}
        </h2>
        <p>{EXAMES.comUmSoApoio(exames.length)}</p>
      </div>
      <ul className={css.umGrade} style={{ gridTemplateRows: `repeat(${linhas}, minmax(34px, auto))` }}>
        {exames.map((exame, i) => (
          <li key={exame.id} className={i % linhas === 0 ? `${css.umItem} ${css.primeiraDaColuna}` : css.umItem}>
            <Link className={css.n} to={paraOExame(childId, exame.id)} data-abre="">
              {exame.nome}
            </Link>
            <span className={css.val}>{valorDoExame(exame.ultimo.valor, exame.casasDecimais)}</span>
            <span className={css.un}>{exame.unidade ?? ''}</span>
            <span className={css.dt}>{dataCurta(exame.ultimo.dataColeta)}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** No telefone, os exames de um valor só ficam numa linha, a um toque. */
function ComUmValorTelefone({ exames, childId, id }: { exames: ExameDaLista[]; childId: string; id: string }) {
  const [aberto, setAberto] = useState(false)
  return (
    <>
      <li className={css.umT}>
        <p>
          <strong>{EXAMES.comUmSoTelefone(exames.length)}</strong>
          {EXAMES.comUmSoTelefoneApoio}
        </p>
        <Botao
          variante="neutro"
          aria-expanded={aberto}
          aria-controls={id}
          aria-label={aberto ? `${EXAMES.esconderOsDeUm} os ${exames.length} exames com um valor só` : EXAMES.verOsDeUmLeitor(exames.length)}
          onClick={() => setAberto((a) => !a)}
        >
          {aberto ? EXAMES.esconderOsDeUm : EXAMES.verOsDeUm(exames.length)}
        </Botao>
      </li>
      <li id={id} hidden={!aberto} className={css.umAberto}>
        <ul className={css.umLista}>
          {exames.map((exame) => (
            <li key={exame.id} className={css.umItem}>
              <Link className={css.n} to={paraOExame(childId, exame.id)} data-abre="">
                {exame.nome}
              </Link>
              <span className={css.val}>
                {valorDoExame(exame.ultimo.valor, exame.casasDecimais)} {exame.unidade ?? ''}
              </span>
              <span className={css.dataDaLinha}>{dataCurta(exame.ultimo.dataColeta)}</span>
            </li>
          ))}
        </ul>
      </li>
    </>
  )
}

/** Só exames de um valor: ainda não há tempo para desenhar, e o fio desce reto até a lista. */
function SoComUmValor({ exames, childId }: { exames: ExameDaLista[]; childId: string }) {
  const { x, recuo } = useFioDaCasa()
  const telefone = useArranjo() === 'telefone'
  return (
    <div className={css.tela}>
      <div className={css.cab}>
        <h2 className={css.redonda}>{EXAMES.titulo}</h2>
        <p>{EXAMES.comUmSoApoio(exames.length)}</p>
      </div>
      <div className={css.antesDoFio} />
      <Fio x={x} py={14} className={css.fioReto}>
        <FioItem fim style={{ paddingLeft: telefone ? recuo : x + 32, paddingRight: telefone ? 16 : 40 }}>
          <ul className={telefone ? css.umLista : css.umGrade} style={telefone ? { margin: 0 } : { gridTemplateRows: `repeat(${Math.ceil(exames.length / 2)}, minmax(34px, auto))` }}>
            {exames.map((exame, i) => (
              <li
                key={exame.id}
                className={!telefone && i % Math.ceil(exames.length / 2) === 0 ? `${css.umItem} ${css.primeiraDaColuna}` : css.umItem}
              >
                <Link className={css.n} to={paraOExame(childId, exame.id)} data-abre="">
                  {exame.nome}
                </Link>
                <span className={css.val}>
                  {valorDoExame(exame.ultimo.valor, exame.casasDecimais)}
                  {telefone && exame.unidade ? ` ${exame.unidade}` : ''}
                </span>
                {telefone ? null : <span className={css.un}>{exame.unidade ?? ''}</span>}
                <span className={telefone ? css.dataDaLinha : css.dt}>{dataCurta(exame.ultimo.dataColeta)}</span>
              </li>
            ))}
          </ul>
        </FioItem>
      </Fio>
    </div>
  )
}

// ---------------------------------------------------------------------------------------------
// Laudo aguardando confirmação: pendura no fio antes de ele virar o eixo
// ---------------------------------------------------------------------------------------------

function AvisoDoLaudo({
  registro,
  outros,
  childId,
  aoMedir,
}: {
  registro: Registro
  outros: number
  childId: string
  aoMedir: (elemento: HTMLElement | null) => void
}) {
  const telefone = useArranjo() === 'telefone'
  const enviadoEm = isoLocal(new Date(registro.enviadoEm))
  const quando = enviadoEm === hojeIso() ? 'hoje' : `em ${dataCurta(enviadoEm)}`
  return (
    <Fio x={telefone ? -20 : -32} py={telefone ? 25 : 34} recebeAEntrada={false} como="div" className={css.avisoFio}>
      <FioItem estado="aceso" como="div" className={css.avisoItem} ref={aoMedir}>
        <Folha className={css.aviso}>
          <Selo codigo="aguardando_confirmacao" />
          <p>
            <strong>{registro.titulo}</strong>
            {registro.dataDoDocumento ? AVISO_DO_LAUDO.coleta(dataCurta(registro.dataDoDocumento)) : ''}
            {AVISO_DO_LAUDO.depois(quando, registro.enviadoPor.ehVoce || registro.podeEsperarPorVoce)}
            {outros > 0 ? AVISO_DO_LAUDO.outros(outros) : ''}
          </p>
          <LinkBotao to={`/c/${childId}/laudo/${registro.documentId}`} cheio={telefone} alto={telefone}>
            {AVISO_DO_LAUDO.conferir(registro.valoresAConferir)}
          </LinkBotao>
        </Folha>
      </FioItem>
    </Fio>
  )
}

// ---------------------------------------------------------------------------------------------
// Vazio, falha e o back de hoje: o fio desce reto até um ponto
// ---------------------------------------------------------------------------------------------

function Vazio({ childId, podeEnviar }: { childId: string; podeEnviar: boolean }) {
  const { x } = useFioDaCasa()
  const telefone = useArranjo() === 'telefone'
  return (
    <div className={css.tela}>
      <div className={css.cab}>
        <h2 className={css.redonda}>{EXAMES.titulo}</h2>
        <p>{VAZIO.apoio}</p>
      </div>
      <div className={css.antesDoFio} />
      <Fio x={x} py={telefone ? 34 : 45} className={css.fioReto}>
        <FioItem estado="futuro" fim className={css.itemReto}>
          <Folha className={css.folhaVazia}>
            <h3 className={css.redonda}>{VAZIO.titulo}</h3>
            {telefone ? (
              <>
                <p>{VAZIO.texto}</p>
                {podeEnviar ? <p>{VAZIO.textoTelefone}</p> : null}
              </>
            ) : (
              <>
                <p>
                  {VAZIO.texto} {VAZIO.textoComputador}
                </p>
                {podeEnviar ? (
                  <div className={css.acoes}>
                    <LinkBotao to={`/c/${childId}/enviar`}>{ACOES.enviarDocumento}</LinkBotao>
                    <span className={css.meta}>{VAZIO.formato}</span>
                  </div>
                ) : null}
              </>
            )}
          </Folha>
        </FioItem>
      </Fio>
    </div>
  )
}

function ListaDeHoje({ exames, childId }: { exames: ExameDaLista[]; childId: string }) {
  const { x } = useFioDaCasa()
  return (
    <div className={css.tela}>
      <div className={css.cab}>
        <h2 className={css.redonda}>{EXAMES.titulo}</h2>
        <p>{EXAMES.hoje(exames.length)}</p>
      </div>
      <div className={css.antesDoFio} />
      <Fio x={x} py={19} className={css.fioReto}>
        <FioItem fim className={css.itemReto}>
          <Folha className={css.hoje}>
            <table>
              <caption className={css.soLeitor}>{EXAMES.hojeLegenda(exames.length)}</caption>
              <thead>
                <tr>
                  <th scope="col">{EXAMES.colunas.exame}</th>
                  <th scope="col" className={css.d}>
                    {EXAMES.colunas.ultimo}
                  </th>
                  <th scope="col" className={css.unidade}>
                    {EXAMES.colunas.unidade}
                  </th>
                  <th scope="col" className={css.dt}>
                    {EXAMES.colunas.coleta}
                  </th>
                </tr>
              </thead>
              <tbody>
                {exames.map((exame) => (
                  <tr key={exame.id}>
                    <th scope="row">
                      <Link to={paraOExame(childId, exame.id)} className={comum.link}>
                        {exame.nome}
                      </Link>
                      <span className={css.coletaNoNome}>{dataCurta(exame.ultimo.dataColeta)}</span>
                    </th>
                    <td className={`${css.d} ${css.val}`}>
                      {valorDoExame(exame.ultimo.valor, exame.casasDecimais)}
                      {exame.unidade ? <span className={css.unNoValor}> {exame.unidade}</span> : null}
                    </td>
                    <td className={css.unidade}>{exame.unidade ?? ''}</td>
                    <td className={css.dt}>{dataCurta(exame.ultimo.dataColeta)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Folha>
        </FioItem>
      </Fio>
    </div>
  )
}
