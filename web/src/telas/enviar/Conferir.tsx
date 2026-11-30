// A conferência (maquetes/20-conferir.html): o papel no visor de um lado e as decisões do outro, o fio descendo entre
// os dois até "Confirmar laudo". Só o que ficou em dúvida aparece; o resto fica recolhido por página. Cada decisão é
// guardada na hora (a tela mostra antes da resposta e volta se falhar); uma confirmação fecha o laudo inteiro, e só
// liga quando o back já aceitou cada decisão (decisoes.ts).
// As regras vêm de src/dominio/envio e de src/api (faltaParaConfirmarOLaudo, valorParaGuardar); aqui fica o arranjo.
import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import type { Decisao } from '../../../contrato/codigos.ts'
import { aoSair } from '../../api/aoSair.ts'
import { faltaParaConfirmarOLaudo, useConfirmarLaudo, useDescartarLaudo, useLeituras } from '../../api/consultas.ts'
import type { Conferencia, Documento, ItemDaConferencia } from '../../api/modelos.ts'
import { hojeMaisEstrito, problemaDaDataInformada } from '../../dominio/envio/conferencia.ts'
import { dataCurta, primeiroNomeDe } from '../../dominio/formatar.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { useTecladoAberto } from '../../estilo/teclado.ts'
import { Carregando } from '../../moldura/Carregando.tsx'
import { FalhaNaBusca } from '../../moldura/FalhaNaBusca.tsx'
import { textoDoErro } from '../../textos/erros.ts'
import { Aviso, Botao, Campo, dataDigitadaParaIso, Doca, FioItem, Folha, isoParaDataDigitada, ItemDeConferencia, SoLeitor } from '../../ui/index.ts'
import { Arranjo, type TopoDaTarefa } from './Arranjo.tsx'
import { useDecisoes, useReleitura, type BuscaDasLeituras } from './decisoes.ts'
import css from './enviar.module.css'
import { arquivoDoDocumento } from './noAparelho.ts'
import { Papel } from './Papel.tsx'
import {
  anuncioDaDecisao,
  ehEnterRepetido,
  estadoDoConfirmar,
  nomeCurto,
  oQueEntrou,
  oQueOConfirmarFecha,
  paginaInteiraEmDuvida,
  resumoDosDecididos,
  semRotaDeDescartar,
  soSemGrafico,
  valorParaOCampo,
} from './regra.ts'
import { CONFERIDO, CONFERIR, DATA, FALHA_DO_LAUDO, motivoDaData, NOME } from './textos.ts'
import {
  AvisoDaBusca,
  GrupoDeDecididos,
  LinhaDecidida,
  PaginasRecolhidas,
  SemGraficoNaFila,
  ValorDaVez,
  ValoresLidos,
  ValorNaFila,
  type BuscaQueFalhou,
} from './Valores.tsx'

/** O nome que a pessoa confirmou ("É de Benício, continuar") e a data guardada valem enquanto a aba estiver aberta. */
const NOMES_ACEITOS = new Set<string>()
const DATAS_GUARDADAS = new Map<string, string>()
// São de quem está usando: saem com a conta (sair, falta de uso ou 401), para não valerem para a próxima.
aoSair(() => {
  NOMES_ACEITOS.clear()
  DATAS_GUARDADAS.clear()
})

export interface PropsDaConferencia {
  doc: Documento
  childId: string
  nomeDaCrianca: string
  topo: (conferencia: Conferencia | null, dataInformada: string | null) => TopoDaTarefa
  aoConfirmar: () => void
  /** O laudo foi descartado: a tela troca a conferência pela frase do descarte, no lugar. */
  aoDescartar: () => void
  /** A nova busca do documento falhou com a tela aberta: a conferência continua, com o aviso no alto. */
  buscaDoDocumento?: BuscaQueFalhou | null
}

export function Conferir({ buscaDoDocumento = null, ...props }: PropsDaConferencia) {
  const { doc, childId } = props
  const leituras = useLeituras(doc.id, childId)
  const { refetch } = leituras
  const buscarDeNovo = useCallback(() => void refetch({ cancelRefetch: false }), [refetch])
  // A falha toma a tela só quando ainda não há o que mostrar, ou quando o laudo deixou de existir para quem olha.
  // Com a conferência na tela, uma nova busca que falha (a rede caiu ao guardar) vira aviso: nada do que foi digitado
  // se perde.
  const sumiu = leituras.isError && leituras.error.tipo === 'nao_encontrado'
  if (leituras.data === undefined || sumiu) {
    if (!leituras.isError) return <Carregando texto={CONFERIDO.buscando} />
    return (
      <FalhaNaBusca
        classeDaTela={css.falhaDaBusca}
        titulo={FALHA_DO_LAUDO}
        erro={leituras.error}
        tentando={leituras.isFetching}
        aoTentarDeNovo={() => void leituras.refetch()}
        naoEncontradoLevaAsCriancas
      />
    )
  }
  // As duas buscas podem falhar juntas (a rede caiu): "Buscar de novo" tenta as duas.
  const busca: BuscaQueFalhou | null = leituras.isError
    ? {
        erro: leituras.error,
        tentando: leituras.isFetching || (buscaDoDocumento?.tentando ?? false),
        tentarDeNovo: () => {
          void leituras.refetch()
          buscaDoDocumento?.tentarDeNovo()
        },
      }
    : buscaDoDocumento
  const releitura: BuscaDasLeituras = { lidoEm: leituras.dataUpdatedAt, buscando: leituras.isFetching, comErro: leituras.isError, buscarDeNovo }
  // A chave: indo de um laudo a outro pela mesma rota, o que era de um (o aberto, o digitado) não vale no outro.
  return <Conferencia key={doc.id} {...props} c={leituras.data} busca={busca} releitura={releitura} />
}

function Conferencia({
  doc,
  childId,
  nomeDaCrianca,
  c,
  topo,
  aoConfirmar,
  aoDescartar,
  busca,
  releitura,
}: Omit<PropsDaConferencia, 'buscaDoDocumento'> & { c: Conferencia; busca: BuscaQueFalhou | null; releitura: BuscaDasLeituras }) {
  const telefone = useArranjo() === 'telefone'
  const decisoes = useDecisoes(doc.id)
  const { relendo, pedirReleitura } = useReleitura(releitura)
  /** Os valores lidos sem dúvida com o editor aberto (um número digitado e ainda não guardado). */
  const [editoresAbertos, setEditoresAbertos] = useState<readonly string[]>([])
  const aoEditar = useCallback((itemId: string, aberto: boolean) => {
    setEditoresAbertos((antes) => (aberto ? [...antes.filter((id) => id !== itemId), itemId] : antes.filter((id) => id !== itemId)))
  }, [])
  const confirmar = useConfirmarLaudo()
  const descartar = useDescartarLaudo()
  const teclado = useTecladoAberto(telefone)
  const primeiroNome = primeiroNomeDe(nomeDaCrianca)

  const [aberto, setAberto] = useState<string | null>(null)
  const [rascunhos, setRascunhos] = useState<Record<string, string>>({})
  const [anuncio, setAnuncio] = useState('')
  const [paginasAbertas, setPaginasAbertas] = useState<number[]>([])
  const [decididosAbertos, setDecididosAbertos] = useState(false)
  const [nomeAceito, setNomeAceito] = useState(() => NOMES_ACEITOS.has(doc.id))
  const [descartando, setDescartando] = useState(false)
  const [dataGuardada, setDataGuardada] = useState<string | null>(() => DATAS_GUARDADAS.get(doc.id) ?? null)
  const [mudandoData, setMudandoData] = useState(false)
  const [textoDaData, setTextoDaData] = useState(() => {
    const guardada = DATAS_GUARDADAS.get(doc.id) ?? c.dataDaColeta.lida
    return guardada ? isoParaDataDigitada(guardada) : ''
  })
  const [erroDaData, setErroDaData] = useState<string | null>(null)
  const [pagina, setPagina] = useState(1)
  const raiz = useRef<HTMLDivElement | null>(null)
  const focarDaVez = useRef(!telefone)
  // A conferência e a busca mais novas, para quem volta de um pedido (a resposta chega depois de outros desenhos).
  const atual = useRef(c)
  const buscaAtual = useRef(busca)
  useEffect(() => {
    atual.current = c
    buscaAtual.current = busca
  })

  const emDuvida = c.emDuvida
  const pendentes = emDuvida.filter((i) => i.faltaDecidir)
  const decididos = emDuvida.filter((i) => !i.faltaDecidir)
  const nomePendente = c.nomeConfere === false && !nomeAceito
  const daVezId = nomePendente ? null : (aberto ?? pendentes[0]?.id ?? null)
  const daVez = emDuvida.find((i) => i.id === daVezId) ?? null
  const precisaData = c.dataDaColeta.precisaInformar
  const dataPendente = precisaData && (dataGuardada === null || mudandoData)
  const dataDaVez = !nomePendente && daVez === null && dataPendente
  const pendencias = faltaParaConfirmarOLaudo(c, precisaData ? dataGuardada : null, hojeMaisEstrito())
  const editando = aberto !== null && !pendentes.some((i) => i.id === aberto)
  const nomePorId = new Map(c.paginas.flatMap((p) => [...p.emDuvida, ...p.semDuvida]).map((i) => [i.id, nomeCurto(i.nome)]))
  const { pode: podeConfirmar, motivo: falta } = estadoDoConfirmar(
    pendencias,
    nomePendente,
    {
      guardando: decisoes.aCaminho,
      naoGuardados: decisoes.naoGuardados.map((id) => nomePorId.get(id) ?? id),
      relendo,
      mudandoValor: editando || editoresAbertos.length > 0,
      mudandoData,
    },
    telefone,
  )
  const inteira = paginaInteiraEmDuvida(c)
  const muitos = emDuvida.length > 3
  const totalDePaginas = doc.totalDePaginas ?? c.paginas.length
  const variasPaginas = c.paginas.length > 1

  // O visor vai à página do valor da vez: é a única vez em que a tela mexe no papel (e só troca de página).
  const paginaDaVez = daVez?.pagina ?? null
  useEffect(() => {
    if (paginaDaVez !== null) setPagina(paginaDaVez)
  }, [paginaDaVez])

  // O foco vai ao campo (ou ao botão) do valor da vez quando ele muda; sem valor da vez, a "Confirmar laudo".
  const chaveDoFoco = `${daVezId ?? ''}|${dataDaVez ? 'data' : ''}|${podeConfirmar ? 'confirmar' : ''}|${nomePendente ? 'nome' : ''}`
  useEffect(() => {
    if (!focarDaVez.current) return
    const alvo = raiz.current?.querySelector<HTMLElement>('[data-foco-da-vez]')
    // No telefone o foco não rola a página sozinho: o item rola até ficar à vista, abaixo do papel preso, e a doca
    // (presa ao pé) não precisa rolar.
    alvo?.focus({ preventScroll: telefone })
    const item = alvo?.closest<HTMLElement>('[data-item-da-vez]')
    if (telefone && item) item.scrollIntoView({ block: 'nearest' })
  }, [chaveDoFoco, telefone])

  // Com o teclado aberto, o valor da vez sobe até logo abaixo do papel: o lido, o campo e "Guardar" à vista.
  useEffect(() => {
    if (!teclado) return
    raiz.current?.querySelector<HTMLElement>('[data-item-da-vez]')?.scrollIntoView({ block: 'start' })
  }, [teclado])

  const emDuvidaTem = (item: ItemDaConferencia) => atual.current.emDuvida.some((i) => i.id === item.id)
  /**
   * Guarda uma decisão. Resolve verdadeiro quando o back aceitou. Na volta: o leitor de tela ouve o que foi guardado;
   * na falha, o valor em dúvida volta a ser o da vez, com o aviso e o que foi digitado (o valor lido sem dúvida
   * mostra a falha no próprio editor).
   */
  const guardar = (item: ItemDaConferencia, decisao: Decisao, valorCorrigido?: number): Promise<boolean> => {
    // O valor lido sem dúvida cuida do próprio foco (volta à célula dele): "Confirmar laudo", que liga quando a resposta
    // chega, não o toma.
    const daFila = emDuvidaTem(item)
    focarDaVez.current = daFila
    if (daFila) setAberto(null)
    return decisoes.guardar(item, decisao, valorCorrigido).then((guardou) => {
      if (guardou) {
        const faltam = atual.current.emDuvida.filter((i) => i.faltaDecidir).length
        setAnuncio(anuncioDaDecisao(item, decisao, valorCorrigido, faltam))
        // O back respondeu: a busca que tinha falhado (a rede caiu) é tentada de novo, para o aviso não ficar velho.
        buscaAtual.current?.tentarDeNovo()
      } else if (emDuvidaTem(item)) {
        focarDaVez.current = true
        setAberto(item.id)
      }
      return guardou
    })
  }
  /**
   * Desistir do valor que falhou: a falha sai, e as leituras são buscadas de novo (o que o back guardou de fato só se
   * sabe lendo). "Confirmar laudo" espera essa leitura.
   */
  const esquecerFalha = (item: ItemDaConferencia) => {
    if (decisoes.falhaDe(item.id) === null) return
    pedirReleitura()
    decisoes.esquecerFalha(item.id)
  }
  const desistir = (item: ItemDaConferencia) => {
    esquecerFalha(item)
    setAberto(null)
  }
  // O Enter segurado: depois de guardar, o foco vai ao controle seguinte, e o mesmo Enter repetido não o aciona.
  const semEnterRepetido = (evento: KeyboardEvent<HTMLDivElement>) => {
    if (!ehEnterRepetido(evento)) return
    evento.preventDefault()
    evento.stopPropagation()
  }
  const rascunhoDe = (item: ItemDaConferencia) => rascunhos[item.id] ?? ''
  const mudarRascunho = (id: string) => (texto: string) => setRascunhos((antes) => ({ ...antes, [id]: texto }))

  const alternarPagina = (numero: number) => {
    setPaginasAbertas((antes) => (antes.includes(numero) ? antes.filter((n) => n !== numero) : [...antes, numero]))
    setPagina(numero)
  }

  const guardarData = () => {
    const iso = dataDigitadaParaIso(textoDaData)
    const problema = problemaDaDataInformada(iso, hojeMaisEstrito())
    if (problema !== null) {
      setErroDaData(problema === 'futura' ? DATA.futura : DATA.errada)
      return
    }
    if (iso === null) return
    focarDaVez.current = true
    DATAS_GUARDADAS.set(doc.id, iso)
    setDataGuardada(iso)
    setMudandoData(false)
    setErroDaData(null)
  }

  const fazerConfirmar = () => {
    if (!podeConfirmar) return
    confirmar.mutate(
      { childId, documentId: doc.id, dataColeta: precisaData ? dataGuardada : undefined },
      { onSuccess: () => aoConfirmar() },
    )
  }

  // ---------------------------------------------------------------------------------------------
  // Os itens do fio
  // ---------------------------------------------------------------------------------------------
  const posicaoDe = (item: ItemDaConferencia) => emDuvida.indexOf(item) + 1
  const pyDoItem = telefone ? 27 : 37
  const itens: ReactNode[] = []

  if (nomePendente) {
    itens.push(
      <FioItem key="nome" estado="aceso" py={pyDoItem}>
        {descartando ? (
          <ItemDeConferencia daVez titulo={NOME.descartarTitulo} motivo={NOME.descartarTexto(primeiroNome, totalDePaginas)}>
            <div className={css.escolha} role="group" aria-label={NOME.descartarTitulo}>
              <Botao
                data-foco-da-vez=""
                carregando={descartar.isPending}
                textoCarregando={NOME.descartando}
                aria-disabled={(descartar.isError && semRotaDeDescartar(descartar.error)) || undefined}
                onClick={() => {
                  if (descartar.isError && semRotaDeDescartar(descartar.error)) return
                  descartar.mutate({ childId, documentId: doc.id }, { onSuccess: () => aoDescartar() })
                }}
              >
                {NOME.descartarSim}
              </Botao>
              <Botao
                variante="neutro"
                onClick={() => {
                  descartar.reset()
                  setDescartando(false)
                }}
              >
                {NOME.descartarNao}
              </Botao>
            </div>
            {descartar.isError ? (
              semRotaDeDescartar(descartar.error) ? (
                <Aviso tom="nota" className={css.aviso} titulo={NOME.naoDescartaTitulo}>
                  {NOME.naoDescartaTexto(primeiroNome)}
                </Aviso>
              ) : (
                <Aviso className={css.aviso} titulo={textoDoErro(descartar.error).titulo}>
                  {textoDoErro(descartar.error).oQueFazer}
                </Aviso>
              )
            ) : null}
          </ItemDeConferencia>
        ) : (
          <ItemDeConferencia daVez titulo={NOME.etapa}>
            <p className={css.motivoNoCorpo}>
              {NOME.textoAntes} <strong className={css.semQuebra}>{nomeDaCrianca}</strong>. {NOME.textoDepois}
            </p>
            <div className={css.escolha}>
              <Botao
                data-foco-da-vez=""
                onClick={() => {
                  focarDaVez.current = true
                  NOMES_ACEITOS.add(doc.id)
                  setNomeAceito(true)
                }}
              >
                {NOME.continuar(primeiroNome)}
              </Botao>
              {doc.podeDescartar ? (
                <Botao variante="neutro" onClick={() => setDescartando(true)}>
                  {NOME.descartar}
                </Botao>
              ) : null}
            </div>
            {doc.podeDescartar ? <p className={css.ajuda}>{NOME.ajudaDescartar(primeiroNome)}</p> : null}
          </ItemDeConferencia>
        )}
      </FioItem>,
    )
  }

  // Os decididos: cada um numa linha, ou todos numa linha só quando a tela precisa do espaço.
  // A nova busca falhou com a conferência na tela: o aviso fica no alto do fio, e tudo continua embaixo dele.
  if (busca) {
    itens.push(
      <FioItem key="busca" estado="semPonto">
        <AvisoDaBusca busca={busca} />
      </FioItem>,
    )
  }

  const algoAbertoAlem = paginasAbertas.length > 0 || dataDaVez || (precisaData && dataGuardada !== null)
  const decididosVisiveis = decididos.filter((i) => i.id !== aberto)
  const agrupar = decididosVisiveis.length > 0 && (inteira !== null || muitos || (decididosVisiveis.length >= 2 && algoAbertoAlem))
  if (agrupar) {
    itens.push(
      <FioItem key="decididos" estado="semPonto">
        <GrupoDeDecididos
          titulo={`${CONFERIR.decididosTitulo(decididosVisiveis.length)}${telefone ? '' : '.'}`}
          resumo={resumoDosDecididos(decididosVisiveis)}
          aberto={decididosAbertos}
          aoAlternar={() => setDecididosAbertos((a) => !a)}
        />
      </FioItem>,
    )
  }
  if (!agrupar || decididosAbertos) {
    for (const item of decididosVisiveis) {
      itens.push(
        <FioItem key={`decidido-${item.id}`} estado="semPonto">
          <LinhaDecidida
            item={item}
            telefone={telefone}
            aoMudar={
              nomePendente
                ? undefined
                : () => {
                    focarDaVez.current = true
                    setRascunhos((antes) => ({ ...antes, [item.id]: valorParaOCampo(item) }))
                    setAberto(item.id)
                  }
            }
          />
        </FioItem>,
      )
    }
  }

  // O valor da vez e os que esperam
  if (daVez) {
    const mudando = !daVez.faltaDecidir
    itens.push(
      <FioItem key={`vez-${daVez.id}`} estado="aceso" py={pyDoItem} data-item-da-vez="">
        <ValorDaVez
          item={daVez}
          posicao={posicaoDe(daVez)}
          total={emDuvida.length}
          paginaInteira={inteira !== null}
          rascunho={rascunhoDe(daVez)}
          aoMudarRascunho={mudarRascunho(daVez.id)}
          falha={decisoes.falhaDe(daVez.id)}
          guardando={decisoes.guardando(daVez.id)}
          aoDecidir={(decisao, valor) => void guardar(daVez, decisao, valor)}
          aoCancelar={mudando ? () => desistir(daVez) : undefined}
          telefone={telefone}
          teclado={teclado}
          focoDaVez
        />
      </FioItem>,
    )
  }
  const fila = pendentes.filter((i) => i.id !== daVezId)
  // Com folga (poucos valores, nada a mais aberto no da vez), o nome não reconhecido aparece inteiro, como na cena.
  const comFolga = !muitos && !nomePendente && !(daVez && decisoes.falhaDe(daVez.id))
  const mostrados = nomePendente ? fila : muitos ? fila.slice(0, 1) : fila
  for (const item of mostrados) {
    const abrir = nomePendente
      ? undefined
      : () => {
          focarDaVez.current = true
          setAberto(item.id)
        }
    if (!telefone && comFolga && soSemGrafico(item)) {
      itens.push(
        <FioItem key={`fila-${item.id}`} py={37}>
          <SemGraficoNaFila
            item={item}
            posicao={posicaoDe(item)}
            total={emDuvida.length}
            guardando={decisoes.guardando(item.id)}
            aoGuardar={() => void guardar(item, 'nao_e_exame')}
          />
        </FioItem>,
      )
    } else {
      itens.push(
        <FioItem key={`fila-${item.id}`} py={telefone ? 28 : 24}>
          <ValorNaFila item={item} posicao={posicaoDe(item)} total={emDuvida.length} telefone={telefone} aoAbrir={abrir} />
        </FioItem>,
      )
    }
  }
  if (muitos && fila.length > 1) {
    itens.push(
      <FioItem key="mais" estado="semPonto">
        <p className={css.mais}>{CONFERIR.maisDepois(fila.length - 1)}</p>
      </FioItem>,
    )
  }

  // As páginas: abertas em lista, ou recolhidas numa linha cada
  const comAceitos = c.paginas.filter((p) => p.semDuvida.length > 0)
  for (const numero of paginasAbertas) {
    const aberta = c.paginas.find((p) => p.numero === numero)
    if (!aberta) continue
    itens.push(
      <FioItem key={`aberta-${numero}`} estado="semPonto">
        <ValoresLidos
          pagina={aberta}
          variasPaginas={variasPaginas}
          telefone={telefone}
          aoFechar={() => alternarPagina(numero)}
          aoMudar={(item, valor) => guardar(item, 'corrigido', valor)}
          aoDesistir={esquecerFalha}
          aoEditar={aoEditar}
          guardandoId={decisoes.guardando}
          falhaDe={decisoes.falhaDe}
        />
      </FioItem>,
    )
  }
  const recolhidas = comAceitos.filter((p) => !paginasAbertas.includes(p.numero))
  if (recolhidas.length > 0) {
    itens.push(
      <FioItem key="recolhidas" estado="semPonto">
        <PaginasRecolhidas paginas={recolhidas} variasPaginas={variasPaginas} telefone={telefone} aoVer={alternarPagina} falhaDe={decisoes.falhaDe} />
      </FioItem>,
    )
  }

  // A data da coleta: uma decisão como os valores, depois deles
  if (precisaData) {
    if (dataGuardada !== null && !mudandoData) {
      itens.push(
        <FioItem key="data-guardada" estado="semPonto">
          <Folha className={css.linha}>
            <p>
              <strong>{DATA.decidida(dataCurta(dataGuardada))}</strong>
              <span className={css.meta}>{DATA.vale(totalDePaginas)}</span>
            </p>
            <Botao variante="neutro" compacto onClick={() => setMudandoData(true)} aria-label={`${CONFERIR.mudar} a data da coleta`}>
              {CONFERIR.mudar}
            </Botao>
          </Folha>
        </FioItem>,
      )
    } else if (dataDaVez) {
      const lida = c.dataDaColeta.lida
      const iso = dataDigitadaParaIso(textoDaData)
      itens.push(
        <FioItem key="data" estado="aceso" py={pyDoItem} data-item-da-vez="">
          <ItemDeConferencia
            daVez
            titulo={DATA.titulo}
            lido={lida && !telefone ? dataCurta(lida) : undefined}
            referencia={lida && doc.dataLiberacao ? dataCurta(doc.dataLiberacao) : undefined}
            rotuloDaReferencia={DATA.liberacao}
            motivo={motivoDaData(c.dataDaColeta.motivos)}
          >
            <Campo
              className={css.campoDaVez}
              rotulo={DATA.rotulo}
              valor={textoDaData}
              aoMudar={(texto) => {
                setErroDaData(null)
                setTextoDaData(texto)
              }}
              mascara="data"
              largura={telefone ? undefined : 200}
              enterKeyHint="done"
              data-foco-da-vez=""
              onKeyDown={(evento) => {
                if (evento.key === 'Enter') {
                  evento.preventDefault()
                  guardarData()
                }
              }}
              aoLado={
                <Botao alto={telefone} aria-disabled={iso === null || undefined} onClick={guardarData}>
                  {CONFERIR.guardar}
                </Botao>
              }
              erro={erroDaData ?? undefined}
              ajuda={lida ? DATA.ajudaLida : DATA.ajuda(telefone ? 1 : totalDePaginas)}
            />
          </ItemDeConferencia>
        </FioItem>,
      )
    } else {
      itens.push(
        <FioItem key="data-na-fila" py={telefone ? 28 : 24}>
          <Folha className={[telefone ? css.linha : css.fechado, css.soTexto, telefone ? css.item2 : null].filter(Boolean).join(' ')}>
            {telefone ? (
              <p>
                <strong>{DATA.titulo}</strong>
                {c.dataDaColeta.lida ? DATA.naFilaDuvida : DATA.naFilaInformar}
              </p>
            ) : (
              <>
                <p>{DATA.titulo}</p>
                <span className={css.contagem}>{(c.dataDaColeta.lida ? DATA.naFilaDuvida : DATA.naFilaInformar).toLowerCase()}</span>
              </>
            )}
          </Folha>
        </FioItem>,
      )
    }
  }

  // Confirmar laudo (no telefone, na doca)
  const entrou = oQueEntrou(c)
  const aoLadoDoConfirmar = falta ?? oQueOConfirmarFecha(totalDePaginas, telefone)
  const idDoQueFalta = `falta-${doc.id}`
  const falhaDoConfirmar = confirmar.isError ? textoDoErro(confirmar.error) : null
  const botaoConfirmar = (
    <Botao
      cheio={telefone}
      alto={telefone}
      className={telefone ? [css.botaoDaDoca, aoLadoDoConfirmar ? null : css.soTexto].filter(Boolean).join(' ') : undefined}
      aria-disabled={!podeConfirmar || undefined}
      aria-describedby={aoLadoDoConfirmar && !telefone ? idDoQueFalta : undefined}
      carregando={confirmar.isPending}
      textoCarregando={CONFERIR.confirmando}
      data-foco-da-vez={podeConfirmar && !daVez && !dataDaVez && !nomePendente ? '' : undefined}
      onClick={fazerConfirmar}
    >
      {CONFERIR.confirmar}
      {telefone && aoLadoDoConfirmar ? <span>{aoLadoDoConfirmar}</span> : null}
    </Botao>
  )
  if (!telefone) {
    itens.push(
      // Preso no pé da coluna enquanto ela rola (css.pe): py e antes já contam os 12 px de cima do pé.
      <FioItem key="confirmar" estado={podeConfirmar ? 'aceso' : 'futuro'} fim py={34} antes={6} className={`${css.confirmar} ${css.pe}`}>
        {botaoConfirmar}
        {aoLadoDoConfirmar ? <span id={idDoQueFalta}>{aoLadoDoConfirmar}</span> : null}
        {falhaDoConfirmar ? (
          <Aviso className={css.falhaDoConfirmar} titulo={falhaDoConfirmar.titulo}>
            {falhaDoConfirmar.oQueFazer}
          </Aviso>
        ) : null}
      </FioItem>,
    )
  }

  const notaDoConfirmar = podeConfirmar
    ? CONFERIR.notaAoConfirmar(entrou.emExames, entrou.semGrafico)
    : inteira !== null
      ? CONFERIR.notaPaginaInteira
      : CONFERIR.nota
  if (telefone && (podeConfirmar || inteira !== null)) {
    itens.push(
      <FioItem key="nota" estado="semPonto">
        <p className={css.nota}>{notaDoConfirmar}</p>
      </FioItem>,
    )
  }
  if (telefone && falhaDoConfirmar) {
    itens.push(
      <FioItem key="falha-confirmar" estado="semPonto">
        <Aviso titulo={falhaDoConfirmar.titulo}>{falhaDoConfirmar.oQueFazer}</Aviso>
      </FioItem>,
    )
  }

  // Título da coluna
  let titulo: string
  let apoio: string
  if (nomePendente) {
    titulo = NOME.titulo(primeiroNome)
    apoio = NOME.apoio
  } else if (pendentes.length > 0 || editando) {
    titulo = CONFERIR.titulo(emDuvida.length)
    apoio =
      inteira !== null
        ? CONFERIR.apoioPaginaInteira(inteira)
        : emDuvida.length === 1
          ? CONFERIR.apoioUm(c.totalDeValores)
          : CONFERIR.apoio(c.totalDeValores, emDuvida.length)
  } else if (dataPendente) {
    titulo = c.dataDaColeta.lida ? DATA.duvidaTitulo : DATA.faltaTitulo
    apoio = c.dataDaColeta.lida ? DATA.duvidaApoio(emDuvida.length, c.totalDeValores) : DATA.faltaApoio(emDuvida.length, c.totalDeValores)
  } else if (emDuvida.length === 0) {
    titulo = CONFERIR.nenhumTitulo
    apoio = CONFERIR.nenhumApoio(c.totalDeValores)
  } else if (paginasAbertas.length > 0) {
    titulo = CONFERIR.faltaConfirmarTitulo
    apoio = CONFERIR.faltaConfirmarApoio
  } else {
    titulo = CONFERIR.decididosTitulo(emDuvida.length)
    apoio = CONFERIR.decididosApoio
  }

  const local = arquivoDoDocumento(doc.id)
  const descricao = `do laudo${doc.laboratorio ? ` do ${doc.laboratorio}` : ''}, como foi enviado`
  const papel = (classe: string | undefined, rodape?: ReactNode) => (
    <Papel
      className={classe}
      documentId={doc.id}
      local={local}
      pagina={pagina}
      totalDePaginas={totalDePaginas}
      aoTrocarPagina={telefone ? undefined : setPagina}
      podeBuscar={doc.podeAbrir}
      podeVer={doc.podeAbrir}
      descricao={descricao}
      rodapeDaTelaCheia={rodape}
    />
  )
  const rodapeDaTelaCheia =
    daVez && telefone ? (
      <ValorDaVez
        item={daVez}
        posicao={posicaoDe(daVez)}
        total={emDuvida.length}
        paginaInteira={inteira !== null}
        rascunho={rascunhoDe(daVez)}
        aoMudarRascunho={mudarRascunho(daVez.id)}
        falha={decisoes.falhaDe(daVez.id)}
        guardando={decisoes.guardando(daVez.id)}
        aoDecidir={(decisao, valor) => void guardar(daVez, decisao, valor)}
        telefone
        curto
      />
    ) : undefined

  return (
    <div ref={raiz} onKeyDownCapture={semEnterRepetido}>
      {/* O leitor de tela ouve cada decisão guardada: o foco já pulou para o próximo valor. */}
      <SoLeitor role="status">{anuncio}</SoLeitor>
      <Arranjo
        topo={topo(c, precisaData ? dataGuardada : null)}
        titulo={titulo}
        apoio={apoio}
        lado={papel(css.visor)}
        papel={{ visor: papel(css.visor, rodapeDaTelaCheia), onde: 'antes', preso: true }}
        tituloSoLeitor
        entreNoTelefone={8}
        depois={telefone ? null : <p className={css.nota}>{notaDoConfirmar}</p>}
        doca={
          telefone ? (
            <Doca tom="claro" ponto={podeConfirmar ? 'aceso' : 'futuro'}>
              {botaoConfirmar}
            </Doca>
          ) : undefined
        }
      >
        {itens}
      </Arranjo>
    </div>
  )
}
