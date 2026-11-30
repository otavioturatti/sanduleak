// O laudo conferido (maquetes/20-conferir.html, confirmado-c e -t; 10-enviar.html, lido-c e -t) e o laudo da família
// visto pela médica, com "Conferir também" (familia-c, familia-conferido-c). Ao confirmar, o fio puxa a pipa: o ponto do
// fim fecha e a pipa do topo sobe 6 px e volta, uma vez.
import { useCallback, useEffect, useState, type KeyboardEvent, type ReactNode } from 'react'
import { useConferirTambem, useLeituras } from '../../api/consultas.ts'
import type { Conferencia, CriancaDaLista, Documento, ItemDaConferencia } from '../../api/modelos.ts'
import { dataCurta, tituloDoLaudo } from '../../dominio/formatar.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { Carregando } from '../../moldura/Carregando.tsx'
import { FalhaNaBusca } from '../../moldura/FalhaNaBusca.tsx'
import { textoDoErro } from '../../textos/erros.ts'
import { Aviso, Botao, FioItem, Folha, LinkBotao, Selo, Selos, usePuxarAPipa } from '../../ui/index.ts'
import { Arranjo, type TopoDaTarefa } from './Arranjo.tsx'
import { useDecisoes, useReleitura, type BuscaDasLeituras } from './decisoes.ts'
import css from './enviar.module.css'
import { diaDaConferencia, quando } from './formato.ts'
import { arquivoDoDocumento } from './noAparelho.ts'
import { Papel } from './Papel.tsx'
import { ehEnterRepetido, estadoDoConfirmar, lidoNaTela, nomeCurto, oQueEntrou, podeDigitar, podeMudarDepoisDaFamilia, valorParaOCampo } from './regra.ts'
import { CONFERIDO, CONFERIR, FALHA_DO_LAUDO, FAMILIA, LENDO } from './textos.ts'
import { AvisoDaBusca, LinhaDecidida, PaginasRecolhidas, ValorDaVez, ValoresLidos, type BuscaQueFalhou } from './Valores.tsx'

/** Como o laudo acabou de chegar aqui: confirmado agora, conferido também agora, ou lido sem dúvida enquanto a pessoa olhava. */
export type Fecho = 'confirmou' | 'conferiu' | 'leu'

function maiuscula(texto: string): string {
  return texto.charAt(0).toUpperCase() + texto.slice(1)
}

function usePuxarDepois(fecho: Fecho | null): void {
  const puxar = usePuxarAPipa()
  useEffect(() => {
    if (fecho === null) return
    // Depois de o fio chegar ao ponto do fim da tela nova.
    const relogio = window.setTimeout(puxar, 700)
    return () => window.clearTimeout(relogio)
  }, [fecho, puxar])
}

/** O papel de um laudo já lido: a prévia do aparelho, se ainda estiver na aba, ou a página do back. */
function PapelDoLaudo({ doc, className, pagina, aoTrocarPagina }: { doc: Documento; className?: string; pagina: number; aoTrocarPagina: (n: number) => void }) {
  const telefone = useArranjo() === 'telefone'
  return (
    <Papel
      className={className}
      documentId={doc.id}
      local={arquivoDoDocumento(doc.id)}
      pagina={pagina}
      totalDePaginas={doc.totalDePaginas ?? 1}
      aoTrocarPagina={telefone ? undefined : aoTrocarPagina}
      podeBuscar={doc.podeAbrir}
      podeVer={doc.podeAbrir}
      descricao={`do laudo${doc.laboratorio ? ` do ${doc.laboratorio}` : ''}, como foi enviado`}
    />
  )
}

/**
 * A busca das leituras: a falha toma a tela só sem nada para mostrar, ou quando o laudo deixou de existir para quem
 * olha. Com a tela aberta, uma nova busca que falha vira aviso no alto do fio (junto com a do documento).
 */
function useBuscaDasLeituras(doc: Documento, childId: string, buscaDoDocumento: BuscaQueFalhou | null) {
  const leituras = useLeituras(doc.id, childId)
  const { refetch } = leituras
  const buscarDeNovo = useCallback(() => void refetch({ cancelRefetch: false }), [refetch])
  const sumiu = leituras.isError && leituras.error.tipo === 'nao_encontrado'
  const tela =
    leituras.data === undefined || sumiu ? (
      leituras.isError ? (
        <FalhaNaBusca
          classeDaTela={css.falhaDaBusca}
          titulo={FALHA_DO_LAUDO}
          erro={leituras.error}
          tentando={leituras.isFetching}
          aoTentarDeNovo={() => void leituras.refetch()}
          naoEncontradoLevaAsCriancas
        />
      ) : (
        <Carregando texto={CONFERIDO.buscando} />
      )
    ) : null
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
  return { c: sumiu ? undefined : leituras.data, tela, busca, releitura }
}

function itemDaBusca(busca: BuscaQueFalhou | null): ReactNode[] {
  if (!busca) return []
  return [
    <FioItem key="busca" estado="semPonto">
      <AvisoDaBusca busca={busca} />
    </FioItem>,
  ]
}

/** "22 valores conferidos estão em Exames e 1 ficou guardado sem gráfico." */
function frasesDoQueEntrou(c: Conferencia): { emExames: string; semGrafico: string | null; juntas: string } {
  const entrou = oQueEntrou(c)
  const emExames = CONFERIDO.emExames(entrou.emExames)
  const semGrafico = entrou.semGrafico.length > 0 ? CONFERIDO.semGrafico(entrou.semGrafico) : null
  const juntas =
    entrou.semGrafico.length === 0
      ? emExames
      : `${emExames.replace(/\.$/, '')} e ${entrou.semGrafico.length === 1 ? '1 ficou guardado' : `${entrou.semGrafico.length} ficaram guardados`} sem gráfico.`
  return { emExames, semGrafico, juntas }
}

/** A meta do registro, como na linha do tempo: a coleta e quem enviou e conferiu. */
function metaDoRegistro(doc: Documento, semDuvida: boolean): string {
  const coleta = doc.dataColeta ? CONFERIDO.coletaEm(dataCurta(doc.dataColeta)) : ''
  const medico = doc.conferidoPor.find((c) => c.grupo === 'saude' && doc.origem === 'familia')
  let quem: string
  if (medico) quem = CONFERIDO.conferidoPorMedico(medico.nome)
  // "Ainda sem conferência do médico" só quando o back diz que não houve; sem saber (nulo), a tela não afirma nada.
  else if (doc.semConferenciaDoMedico === true) quem = doc.enviadoPorVoce ? CONFERIDO.enviadoPorVoceSemMedico : CONFERIDO.semMedico
  else if (doc.enviadoPorVoce) quem = semDuvida ? CONFERIDO.enviadoPorVoce(quando(doc.enviadoEm).replace(/ às .*$/, '')) : CONFERIDO.enviadoEConferido
  else quem = ''
  return [coleta, quem].filter(Boolean).join(' ')
}

function RegistroConferido({ doc, crianca, semDuvida, telefone }: { doc: Documento; crianca: CriancaDaLista; semDuvida: boolean; telefone: boolean }) {
  const acao = crianca.pode.verExames ? (
    <LinkBotao to={`/c/${crianca.id}/exames`} cheio={telefone} alto={telefone}>
      {CONFERIDO.verEmExames}
    </LinkBotao>
  ) : (
    <LinkBotao to={`/c/${crianca.id}`} cheio={telefone} alto={telefone}>
      {CONFERIDO.verLinha}
    </LinkBotao>
  )
  return (
    <Folha como="article" nova className={css.registro}>
      <h3 className={css.registroTitulo}>{tituloDoLaudo(doc.laboratorio)}</h3>
      <p className={css.meta}>{metaDoRegistro(doc, semDuvida)}</p>
      <Selos className={css.selos}>
        {doc.origem === 'familia' ? <Selo codigo="enviado_pela_familia" /> : null}
        <Selo codigo="conferido" />
      </Selos>
      <div className={css.acoes}>{acao}</div>
    </Folha>
  )
}

export interface PropsDoConferido {
  doc: Documento
  crianca: CriancaDaLista
  topo: (c: Conferencia | null) => TopoDaTarefa
  fecho: Fecho | null
  /** A nova busca do documento falhou com a tela aberta: a tela continua, com o aviso no alto. */
  buscaDoDocumento?: BuscaQueFalhou | null
}

export function Conferido({ doc, crianca, topo, fecho, buscaDoDocumento = null }: PropsDoConferido) {
  const { c, tela, busca } = useBuscaDasLeituras(doc, crianca.id, buscaDoDocumento)
  usePuxarDepois(c ? fecho : null)
  const telefone = useArranjo() === 'telefone'
  const [pagina, setPagina] = useState(1)
  const [aberta, setAberta] = useState<number | null>(null)
  if (c === undefined) return tela
  const semDuvida = c.emDuvida.length === 0
  const lidoAgora = semDuvida && fecho === 'leu'
  const frases = frasesDoQueEntrou(c)
  const total = doc.totalDePaginas ?? c.paginas.length
  const minha = doc.conferidoPor.find((x) => x.ehVoce) ?? null
  const ultima = doc.conferidoPor[doc.conferidoPor.length - 1] ?? null
  const depoisDaFamilia = doc.origem === 'familia' && minha !== null && minha.grupo === 'saude'
  const mudadosPorMim = c.paginas.flatMap((p) => [...p.emDuvida, ...p.semDuvida]).filter((i) => i.decididaPor?.ehVoce).length

  let apoio: string
  if (lidoAgora) apoio = telefone ? CONFERIDO.semDuvidaApoioTelefone(c.totalDeValores) : CONFERIDO.semDuvidaApoio(c.totalDeValores)
  else if (depoisDaFamilia && minha) apoio = CONFERIDO.depoisDaFamilia(maiuscula(diaDaConferencia(minha.em)))
  else if (ultima) {
    const por = ultima.ehVoce ? CONFERIDO.porVoce : ultima.nome ? CONFERIDO.por(ultima.nome) : ultima.grupo === 'familia' ? CONFERIDO.pelaFamilia : ''
    const fim = telefone ? CONFERIDO.lidosNasPaginas(c.totalDeValores, total) : CONFERIDO.paginasConfirmadas(total)
    apoio = `${maiuscula(diaDaConferencia(ultima.em))}${por ? `, ${por}` : ''}. ${fim}`
  } else apoio = CONFERIDO.paginasConfirmadas(total)

  const itens: ReactNode[] = itemDaBusca(busca)
  if (lidoAgora && !telefone) {
    itens.push(
      <FioItem key="recebido" className={css.passo} py={11} antes={20}>
        <strong>{LENDO.recebido}</strong>
        <span className={css.meta}>{quando(doc.enviadoEm)}</span>
      </FioItem>,
    )
    for (const p of c.paginas) {
      itens.push(
        <FioItem key={`pagina-${p.numero}`} className={css.passo} py={11} antes={20}>
          <strong>{`Página ${p.numero} de ${total}`}</strong>
          <span className={css.meta}>{p.estado === 'falhou' ? LENDO.naoLida : LENDO.lida}</span>
        </FioItem>,
      )
    }
  }
  if (lidoAgora) {
    const todos = c.paginas.flatMap((p) => p.semDuvida)
    const pagina1 = c.paginas[0]
    if (aberta !== null && pagina1) {
      itens.push(
        <FioItem key="aberta" estado="semPonto">
          <ValoresLidos
            pagina={c.paginas.find((p) => p.numero === aberta) ?? pagina1}
            variasPaginas={c.paginas.length > 1}
            telefone={telefone}
            aoFechar={() => setAberta(null)}
            guardandoId={() => false}
            falhaDe={() => null}
          />
        </FioItem>,
      )
    } else {
      itens.push(
        <FioItem key="sem-duvida" estado="semPonto">
          <Folha className={[css.linha, css.semDuvida].join(' ')}>
            <p>
              <strong>{CONFERIR.aceitosTelefone(todos.length)}</strong>
              {telefone ? null : (
                <span className={css.meta}>
                  {todos.slice(0, 2).map((i) => nomeCurto(i.nome)).join(', ')}
                  {todos.length > 2 ? CONFERIDO.emaisN(todos.length - 2) : ''}
                </span>
              )}
            </p>
            <Botao variante="neutro" compacto onClick={() => setAberta(pagina1?.numero ?? 1)} aria-label={`${CONFERIR.ver} os ${todos.length} valores lidos sem dúvida`}>
              {CONFERIR.ver}
            </Botao>
          </Folha>
        </FioItem>,
      )
    }
  } else {
    itens.push(
      <FioItem key="resumo" estado="semPonto">
        <Folha className={css.resumo}>
          {depoisDaFamilia ? (
            <>
              <p>
                <strong>{CONFERIDO.voceMudou(mudadosPorMim)}</strong>
              </p>
              <p>{frases.juntas}</p>
            </>
          ) : (
            <>
              <p>
                <strong>{frases.emExames}</strong>
              </p>
              {frases.semGrafico ? <p>{frases.semGrafico}</p> : null}
            </>
          )}
        </Folha>
      </FioItem>,
    )
  }
  itens.push(
    <FioItem key="registro" estado="aceso" pulsa={false} fim py={telefone ? 30 : 35}>
      <RegistroConferido doc={doc} crianca={crianca} semDuvida={semDuvida} telefone={telefone} />
    </FioItem>,
  )

  return (
    <Arranjo
      topo={topo(c)}
      titulo={lidoAgora ? CONFERIDO.semDuvidaTitulo : CONFERIDO.titulo}
      apoio={apoio}
      lado={<PapelDoLaudo doc={doc} className={css.visor} pagina={pagina} aoTrocarPagina={setPagina} />}
      papel={lidoAgora ? { visor: <PapelDoLaudo doc={doc} className={css.visor} pagina={pagina} aoTrocarPagina={setPagina} />, onde: 'antes' } : undefined}
      entreNoTelefone={16}
      depois={telefone ? null : <p className={lidoAgora ? css.notaMaior : css.nota}>{lidoAgora ? CONFERIDO.semDuvidaNota : CONFERIDO.nota}</p>}
    >
      {itens}
    </Arranjo>
  )
}

export interface PropsDaFamilia {
  doc: Documento
  crianca: CriancaDaLista
  topo: (c: Conferencia | null) => TopoDaTarefa
  aoConferir: () => void
  /** A nova busca do documento falhou com a tela aberta: a tela continua, com o aviso no alto. */
  buscaDoDocumento?: BuscaQueFalhou | null
}

/**
 * A médica abre o laudo que a família conferiu: vê o papel e os valores, pode mudar um valor (quando o documento
 * deixa) e "Conferir também", que só liga quando o back já aceitou o que ela mudou.
 */
export function LaudoDaFamilia({ doc, crianca, topo, aoConferir, buscaDoDocumento = null }: PropsDaFamilia) {
  const { c, tela, busca, releitura } = useBuscaDasLeituras(doc, crianca.id, buscaDoDocumento)
  const telefone = useArranjo() === 'telefone'
  const decisoes = useDecisoes(doc.id)
  const { relendo, pedirReleitura } = useReleitura(releitura)
  const conferir = useConferirTambem()
  const [pagina, setPagina] = useState(1)
  const [abertas, setAbertas] = useState<number[]>([])
  const [mudando, setMudando] = useState<string | null>(null)
  const [rascunho, setRascunho] = useState('')
  const [editoresAbertos, setEditoresAbertos] = useState<readonly string[]>([])
  const aoEditar = useCallback((itemId: string, aberto: boolean) => {
    setEditoresAbertos((antes) => (aberto ? [...antes.filter((id) => id !== itemId), itemId] : antes.filter((id) => id !== itemId)))
  }, [])
  if (c === undefined) return tela
  // Desistir do valor que falhou: a falha sai e as leituras são buscadas de novo; "Conferir também" espera.
  const esquecerFalha = (item: ItemDaConferencia) => {
    if (decisoes.falhaDe(item.id) === null) return
    pedirReleitura()
    decisoes.esquecerFalha(item.id)
  }
  const semEnterRepetido = (evento: KeyboardEvent<HTMLDivElement>) => {
    if (!ehEnterRepetido(evento)) return
    evento.preventDefault()
    evento.stopPropagation()
  }
  const frases = frasesDoQueEntrou(c)
  const daFamilia = doc.conferidoPor.find((x) => x.grupo === 'familia') ?? null
  const podeMudar = podeMudarDepoisDaFamilia(doc)

  const mudar = (item: ItemDaConferencia, valor: number): Promise<boolean> =>
    decisoes.guardar(item, 'corrigido', valor).then((guardou) => {
      if (guardou) setMudando((antes) => (antes === item.id ? null : antes))
      return guardou
    })
  const detalhe = (item: ItemDaConferencia): string | null | undefined => {
    const lido = lidoNaTela(item)
    if (!lido || !item.nomeReconhecido) return undefined
    if (item.decididaPor?.ehVoce) return FAMILIA.voceMudou(lido)
    if (item.decisao === 'corrigido') return FAMILIA.familiaCorrigiu(lido)
    return undefined
  }

  const itens: ReactNode[] = [
    ...itemDaBusca(busca),
    <FioItem key="familia" estado="semPonto">
      <Folha className={css.etapaFamilia}>
        <Selos className={css.selos}>
          <Selo codigo="enviado_pela_familia" />
          <Selo codigo="conferido" />
        </Selos>
        {daFamilia ? (
          <p>
            <strong>{FAMILIA.conferidoEm(diaDaConferencia(daFamilia.em))}</strong>
          </p>
        ) : null}
        <p>{frases.juntas}</p>
      </Folha>
    </FioItem>,
  ]
  for (const item of c.emDuvida) {
    if (mudando === item.id) {
      itens.push(
        <FioItem key={`mudando-${item.id}`} estado="aceso" py={telefone ? 27 : 37}>
          <ValorDaVez
            item={item}
            posicao={c.emDuvida.indexOf(item) + 1}
            total={c.emDuvida.length}
            paginaInteira={false}
            rascunho={rascunho}
            aoMudarRascunho={setRascunho}
            falha={decisoes.falhaDe(item.id)}
            guardando={decisoes.guardando(item.id)}
            aoDecidir={(decisao, valor) => {
              if (decisao === 'corrigido' && valor !== undefined) void mudar(item, valor)
            }}
            aoCancelar={() => {
              esquecerFalha(item)
              setMudando(null)
            }}
            telefone={telefone}
            focoDaVez
            permiteNaoEExame={false}
          />
        </FioItem>,
      )
      continue
    }
    itens.push(
      <FioItem key={`decidido-${item.id}`} estado="semPonto">
        <LinhaDecidida
          item={item}
          telefone={telefone}
          detalhe={detalhe(item)}
          aoMudar={
            // A médica só corrige o número: sem campo (unidade sem conversão), não há o que mudar aqui.
            podeMudar && podeDigitar(item)
              ? () => {
                  setRascunho(valorParaOCampo(item))
                  setMudando(item.id)
                }
              : undefined
          }
        />
      </FioItem>,
    )
  }
  for (const numero of abertas) {
    const aberta = c.paginas.find((p) => p.numero === numero)
    if (!aberta) continue
    itens.push(
      <FioItem key={`aberta-${numero}`} estado="semPonto">
        <ValoresLidos
          pagina={aberta}
          variasPaginas={c.paginas.length > 1}
          telefone={telefone}
          aoFechar={() => setAbertas((antes) => antes.filter((n) => n !== numero))}
          aoMudar={podeMudar ? mudar : undefined}
          aoDesistir={esquecerFalha}
          aoEditar={aoEditar}
          guardandoId={decisoes.guardando}
          falhaDe={decisoes.falhaDe}
        />
      </FioItem>,
    )
  }
  const recolhidas = c.paginas.filter((p) => p.semDuvida.length > 0 && !abertas.includes(p.numero))
  if (recolhidas.length > 0) {
    itens.push(
      <FioItem key="recolhidas" estado="semPonto">
        <PaginasRecolhidas
          paginas={recolhidas}
          variasPaginas={c.paginas.length > 1}
          telefone={telefone}
          aoVer={(numero) => {
            setAbertas((antes) => [...antes, numero])
            setPagina(numero)
          }}
          falhaDe={decisoes.falhaDe}
        />
      </FioItem>,
    )
  }
  const falhaDoConferir = conferir.isError ? textoDoErro(conferir.error) : null
  const nomePorId = new Map(c.paginas.flatMap((p) => [...p.emDuvida, ...p.semDuvida]).map((i) => [i.id, nomeCurto(i.nome)]))
  // Como "Confirmar laudo": só liga quando o back já aceitou o que ela mudou, e nada está aberto.
  const { pode: podeConferir, motivo } = estadoDoConfirmar(
    [],
    false,
    {
      guardando: decisoes.aCaminho,
      naoGuardados: decisoes.naoGuardados.map((id) => nomePorId.get(id) ?? id),
      relendo,
      mudandoValor: mudando !== null || editoresAbertos.length > 0,
      mudandoData: false,
    },
    telefone,
  )
  const editando = !podeConferir
  itens.push(
    // No computador, presa no pé da coluna enquanto ela rola (css.pe): py e antes contam os 12 px de cima do pé.
    <FioItem key="conferir" estado={editando ? 'futuro' : 'aceso'} fim py={telefone ? 38 : 52} antes={telefone ? undefined : 4} className={telefone ? undefined : css.pe}>
      <Folha como="article" nova={!editando} className={css.acaoFim}>
        <Botao
          cheio={telefone}
          alto={telefone}
          aria-disabled={editando || undefined}
          carregando={conferir.isPending}
          textoCarregando={FAMILIA.conferindo}
          onClick={() => {
            if (editando) return
            conferir.mutate({ childId: crianca.id, documentId: doc.id }, { onSuccess: () => aoConferir() })
          }}
        >
          {FAMILIA.conferirTambem}
        </Botao>
        <p>{motivo ? `${motivo}.` : FAMILIA.conferirTambemTexto}</p>
        {falhaDoConferir ? (
          <Aviso className={css.aviso} titulo={falhaDoConferir.titulo}>
            {falhaDoConferir.oQueFazer}
          </Aviso>
        ) : null}
      </Folha>
    </FioItem>,
  )

  return (
    <div onKeyDownCapture={semEnterRepetido}>
      <Arranjo
        topo={topo(c)}
        titulo={FAMILIA.titulo}
        apoio={doc.semConferenciaDoMedico === true ? FAMILIA.apoioSemMedico : FAMILIA.apoio}
        lado={<PapelDoLaudo doc={doc} className={css.visor} pagina={pagina} aoTrocarPagina={setPagina} />}
        papel={{ visor: <PapelDoLaudo doc={doc} className={css.visor} pagina={pagina} aoTrocarPagina={setPagina} />, onde: 'antes', preso: true }}
      >
        {itens}
      </Arranjo>
    </div>
  )
}
