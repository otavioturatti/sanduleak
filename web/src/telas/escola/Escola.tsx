// A casa da criança para a escola (maquetes/50-escola.html: inicio, aviso, rolada, ciente, guardada, vazio).
// Quem usa é uma professora, no computador da escola ou no telefone, no corredor: em segundos ela precisa saber
// como lidar com a criança hoje, ver os avisos de quem cuida e deixar uma observação curta.
// A escola nunca recebe documento de saúde: a rota da escola só traz o cartão, os avisos e as observações.
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'
import { Navigate, useLocation } from 'react-router'
import { chaves, useMarcarCiente, useVisaoDaEscola } from '../../api/consultas.ts'
import { ehErroDaApi } from '../../api/erros.ts'
import type { Aviso as AvisoDoModelo, Observacao, SobreACrianca, VisaoDaEscola } from '../../api/modelos.ts'
import { dataCurta, isoLocal, minusculaInicial, primeiroNomeDe } from '../../dominio/formatar.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import comum from '../../estilo/comum.module.css'
import { Carregando } from '../../moldura/Carregando.tsx'
import { FalhaNaBusca } from '../../moldura/FalhaNaBusca.tsx'
import { casaDaCrianca } from '../../moldura/permissoes.ts'
import { useCriancaDaRota } from '../../moldura/Sessao.tsx'
import { useAjustarTopo } from '../../moldura/topoDaCasa.ts'
import { NAO_ENCONTRADO, textoDoErro } from '../../textos/erros.ts'
import { OUTROS_SELOS } from '../../textos/selos.ts'
import { Aviso, Botao, Doca, Fio, FioItem, Folha, LinhasDoSobre, LinkBotao, Selo, SoLeitor } from '../../ui/index.ts'
import {
  DE_QUEM,
  horaDoCiente,
  pedeCiente,
  separarAvisos,
  temCiente,
  type CientesDestaAbertura,
} from './avisos.ts'
import { arrumarCartao } from './cartao.ts'
import { lerGuardada, type ObservacaoGuardada } from './comum.ts'
import css from './escola.module.css'
import { Nota } from './Nota.tsx'
import { hora, quandoChegou, quandoMarcou } from './quando.ts'

/** No computador, a vertical do fio da escola: sem idade nem botão no topo, a folha se alinha com o nome (168). */
const X_DO_FIO_DA_ESCOLA = 140
const INICIO_DA_LISTA = 168
const RECUO_DA_ESCOLA = INICIO_DA_LISTA - X_DO_FIO_DA_ESCOLA
/** Quantas observações a casa mostra no computador; as outras ficam em "Ver todas". */
const OBSERVACOES_NA_CASA = 2

// A saída por falta de uso não mora aqui: ela vale em toda tela da conta de escola, e a Guarda a monta
// (moldura/SaidaPorFaltaDeUso.tsx).
export default function Escola() {
  const { childId = '', crianca, perfil } = useCriancaDaRota()
  if (!crianca) return null
  // A Guarda já levou para a casa dele quem não é escola (a família também lê esta rota). Fica a defesa, antes de
  // qualquer leitura: quem não é escola não dispara a leitura da página da escola, que entraria no registro de acessos.
  if (perfil?.papel !== 'escola') return <Navigate to={casaDaCrianca(crianca) ?? '/criancas'} replace />
  return <CasaDaEscola childId={childId} primeiroNome={primeiroNomeDe(crianca.nome)} />
}

function CasaDaEscola({ childId, primeiroNome }: { childId: string; primeiroNome: string }) {
  const telefone = useArranjo() === 'telefone'
  useAjustarTopo({ xDoFio: X_DO_FIO_DA_ESCOLA, recuoDoFio: RECUO_DA_ESCOLA })
  const visao = useVisaoDaEscola(childId)
  const consultas = useQueryClient()
  const [listaConferida, setListaConferida] = useState(false)
  const naoEncontrado = ehErroDaApi(visao.error) && visao.error.tipo === 'nao_encontrado'

  // 404 na rota da escola: o acesso pode ter sido encerrado. A lista de crianças é conferida de novo; se a criança
  // saiu dela, a guarda mostra "não encontramos" sem o nome. Se continua, a tela diz o mesmo, sem dizer o porquê.
  useEffect(() => {
    if (!naoEncontrado) return
    let viva = true
    void consultas.invalidateQueries({ queryKey: chaves.criancas() }).finally(() => {
      if (viva) setListaConferida(true)
    })
    return () => {
      viva = false
    }
  }, [naoEncontrado, consultas])

  const buscando = `Buscando a página de ${primeiroNome}`
  let corpo
  if (naoEncontrado) corpo = listaConferida ? <NaoEncontradoNaCasa telefone={telefone} /> : <Carregando texto={buscando} />
  else if (visao.error)
    corpo = (
      <FalhaNaBusca
        classeDaTela={css.antesDaFalha}
        titulo={`Não deu para abrir a página de ${primeiroNome}`}
        erro={visao.error}
        tentando={visao.isFetching}
        aoTentarDeNovo={() => void visao.refetch()}
      />
    )
  else if (!visao.data) corpo = <Carregando texto={buscando} />
  else corpo = <PaginaDaEscola childId={childId} primeiroNome={primeiroNome} visao={visao.data} telefone={telefone} />

  return corpo
}

interface PropsDaPagina {
  childId: string
  primeiroNome: string
  visao: VisaoDaEscola
  telefone: boolean
}

function PaginaDaEscola({ childId, primeiroNome, visao, telefone }: PropsDaPagina) {
  const local = useLocation()
  const guardada = lerGuardada(local.state)
  const marcar = useMarcarCiente()
  const [nestaAbertura, setNestaAbertura] = useState<CientesDestaAbertura>(new Map())
  const [falhas, setFalhas] = useState<ReadonlyMap<string, unknown>>(new Map())
  const [anuncio, setAnuncio] = useState('')
  const [abertos, setAbertos] = useState({ avisos: false, observacoes: false })
  const idDosVistos = useId()
  const idDasObservacoes = useId()
  const idDoTitulo = useId()

  // A região que o leitor de tela ouve já existe vazia quando a página abre: o texto entra depois, para ser lido.
  useEffect(() => {
    if (guardada) setAnuncio(`Observação guardada às ${hora(guardada.em)}.`)
  }, [guardada?.id])

  const { noAlto, vistos, daVez } = separarAvisos(visao.avisos, nestaAbertura)
  const observacoes = visao.observacoes
    .filter((o) => o.daMinhaConta)
    .sort((a, b) => Date.parse(b.criadaEm) - Date.parse(a.criadaEm))
  const semAviso = visao.avisos.length === 0
  const novaObservacao = `/c/${childId}/escola/observacao`
  // Um botão principal e um ponto aceso por tela: o aviso novo, se houver; no telefone, logo depois de guardar,
  // a confirmação no alto; senão, as observações.
  const guardadaAcesa = telefone && guardada !== null && daVez === null
  const observacoesAcesas = daVez === null && !guardadaAcesa

  const marcarCiente = (aviso: AvisoDoModelo) => {
    setFalhas((antes) => sem(antes, aviso.id))
    setNestaAbertura((antes) => new Map(antes).set(aviso.id, null))
    marcar.mutate(
      { childId, alertId: aviso.id },
      {
        onSuccess: () => {
          setNestaAbertura((antes) => new Map(antes).set(aviso.id, new Date().toISOString()))
          setAnuncio('Ciente marcado. Quem escreveu o aviso e a família veem a hora.')
        },
        onError: (erro) => {
          setNestaAbertura((antes) => sem(antes, aviso.id))
          setFalhas((antes) => new Map(antes).set(aviso.id, erro))
        },
      },
    )
  }

  const verGuardada = () => {
    setAbertos((a) => ({ ...a, observacoes: true }))
    // Depois de a lista abrir: leva o foco à observação nova, que fica à vista.
    requestAnimationFrame(() => {
      const nota = guardada ? document.getElementById(`observacao-${guardada.id}`) : null
      nota?.focus()
      nota?.scrollIntoView({ block: 'center' })
    })
  }

  const itemDoAviso = (aviso: AvisoDoModelo) => (
    <FioItem
      key={`aviso-${aviso.id}`}
      estado={aviso.id === daVez ? 'aceso' : 'normal'}
      py={telefone ? 26 : nestaAbertura.has(aviso.id) || pedeCiente(aviso, nestaAbertura) ? 29 : 23}
      className={css.item}
      data-ponto={aviso.id === daVez ? 'aceso' : 'normal'}
      data-aviso={aviso.id}
    >
      <CartaoDoAviso
        aviso={aviso}
        aceso={aviso.id === daVez}
        nestaAbertura={nestaAbertura}
        telefone={telefone}
        marcando={marcar.isPending && marcar.variables?.alertId === aviso.id}
        falha={falhas.get(aviso.id)}
        aoMarcar={() => marcarCiente(aviso)}
      />
    </FioItem>
  )

  return (
    <div className={css.pagina}>
      <SoLeitor role="status">{anuncio}</SoLeitor>
      <Fio x={telefone ? 28 : X_DO_FIO_DA_ESCOLA - INICIO_DA_LISTA} entre={telefone ? 14 : 12}>
        {telefone && guardada ? (
          <FioItem
            key="guardada"
            estado={guardadaAcesa ? 'aceso' : 'normal'}
            py={22}
            className={css.item}
            data-ponto={guardadaAcesa ? 'aceso' : 'normal'}
            data-item="guardada"
          >
            <div className={css.linhaVer}>
              <p className={css.guardou}>Observação guardada às {hora(guardada.em)}.</p>
              <Botao variante="neutro" className={css.ver} onClick={verGuardada} aria-label="Ver a observação que você acabou de guardar">
                Ver
              </Botao>
            </div>
          </FioItem>
        ) : null}

        {noAlto.map(itemDoAviso)}

        <FioItem
          key="sobre"
          estado={temCartao(visao.sobre) ? 'normal' : 'futuro'}
          py={telefone ? 30 : 35}
          className={css.item}
          data-ponto={temCartao(visao.sobre) ? 'normal' : 'futuro'}
          data-item="sobre"
        >
          <Cartao sobre={visao.sobre} primeiroNome={primeiroNome} />
        </FioItem>

        {telefone && vistos.length > 0 ? (
          <FioItem key="vistos" py={22} className={css.item} data-ponto="normal" data-item="vistos">
            <div className={css.linhaVer}>
              <p>
                <strong>{vistos.length === 1 ? '1 aviso' : `${vistos.length} avisos`}</strong>, você já marcou ciente
              </p>
              <Botao
                variante="neutro"
                className={css.ver}
                aria-expanded={abertos.avisos}
                aria-controls={idDosVistos}
                aria-label={
                  abertos.avisos
                    ? 'Recolher os avisos que já têm ciente'
                    : vistos.length === 1
                      ? 'Ver o aviso que já tem ciente'
                      : `Ver os ${vistos.length} avisos que já têm ciente`
                }
                onClick={() => setAbertos((a) => ({ ...a, avisos: !a.avisos }))}
              >
                {abertos.avisos ? 'Recolher' : vistos.length === 1 ? 'Ver o aviso' : `Ver os ${vistos.length}`}
              </Botao>
            </div>
            {abertos.avisos ? (
              <div id={idDosVistos} className={css.aberto}>
                {vistos.map((aviso) => (
                  <CartaoDoAviso key={aviso.id} aviso={aviso} aceso={false} nestaAbertura={nestaAbertura} telefone />
                ))}
              </div>
            ) : null}
          </FioItem>
        ) : (
          vistos.map(itemDoAviso)
        )}

        {semAviso ? (
          <FioItem key="sem-aviso" estado="futuro" py={telefone ? 12 : 22} className={css.item} data-ponto="futuro" data-item="sem-aviso">
            <p className={css.nenhum}>
              {telefone
                ? 'Nenhum aviso para a escola. Quando chegar um, ele aparece aqui.'
                : 'Nenhum aviso para a escola. Quando a família ou um profissional mandar um aviso, ele aparece aqui.'}
            </p>
          </FioItem>
        ) : null}

        <FioItem
          key="observacoes"
          estado={observacoesAcesas ? 'aceso' : 'normal'}
          fim
          py={telefone ? (observacoes.length === 0 ? 14 : 22) : 22}
          className={css.item}
          data-item="observacoes"
          data-ponto={observacoesAcesas ? 'aceso' : 'normal'}
        >
          {telefone && observacoes.length > 0 ? (
            <>
              <div className={css.linhaVer}>
                <p>
                  <strong>{observacoes.length === 1 ? '1 observação' : `${observacoes.length} observações`}</strong> que
                  você escreveu
                </p>
                <Botao
                  variante="neutro"
                  className={css.ver}
                  aria-expanded={abertos.observacoes}
                  aria-controls={idDasObservacoes}
                  aria-label={
                    abertos.observacoes
                      ? 'Recolher as observações que você escreveu'
                      : observacoes.length === 1
                        ? 'Ver a observação que você escreveu'
                        : `Ver as ${observacoes.length} observações que você escreveu`
                  }
                  onClick={() => setAbertos((a) => ({ ...a, observacoes: !a.observacoes }))}
                >
                  {abertos.observacoes ? 'Recolher' : observacoes.length === 1 ? 'Ver' : `Ver as ${observacoes.length}`}
                </Botao>
              </div>
              {abertos.observacoes ? (
                <section id={idDasObservacoes} className={css.aberto} aria-labelledby={idDoTitulo}>
                  <h2 id={idDoTitulo} className={comum.soLeitor}>
                    As observações que você escreveu
                  </h2>
                  {observacoes.map((o) => (
                    <Nota key={o.id} observacao={o} nova={o.id === guardada?.id} />
                  ))}
                </section>
              ) : null}
            </>
          ) : (
            <Observacoes
              observacoes={observacoes}
              novaObservacao={novaObservacao}
              principal={observacoesAcesas}
              guardada={guardada}
              telefone={telefone}
            />
          )}
        </FioItem>
      </Fio>

      {observacoes.length === 0 ? (
        <p className={css.bomSaber}>
          {telefone
            ? 'Cada vez que você abre esta página, isso fica no histórico de acessos, que a família vê.'
            : 'Computador de uso comum? Use "Sair", no alto, ao terminar. Fechar a janela não encerra a entrada na hora; sem uso, ela fecha sozinha depois de um tempo. Cada vez que você abre esta página, isso fica no histórico de acessos, que a família vê.'}
        </p>
      ) : null}

      {telefone ? (
        <Doca>
          <LinkBotao to={novaObservacao} variante={daVez === null ? 'principal' : 'contorno'} cheio alto>
            Nova observação
          </LinkBotao>
        </Doca>
      ) : null}
    </div>
  )
}

function sem<V>(mapa: ReadonlyMap<string, V>, id: string): Map<string, V> {
  const novo = new Map(mapa)
  novo.delete(id)
  return novo
}

function temCartao(sobre: SobreACrianca): boolean {
  return sobre.texto !== null && sobre.linhas.length > 0
}

/** "Sobre a criança": o texto da família, com a linha da crise primeiro e em letra maior. */
function Cartao({ sobre, primeiroNome }: { sobre: SobreACrianca; primeiroNome: string }) {
  const id = useId()
  if (!temCartao(sobre)) {
    return (
      <Folha como="article" className={css.sobre} aria-labelledby={id}>
        <header className={css.sobreCab}>
          <h2 id={id} className={css.sobreTitulo}>
            Sobre a criança
          </h2>
        </header>
        <p className={css.sobreVazio}>
          Aqui aparece o que a família escrever sobre {primeiroNome}: como se comunica, o que acalma e o que fazer
          numa crise.
        </p>
        <p className={css.sobreVazioNota}>Até lá, vale combinar esses pontos direto com a família.</p>
      </Folha>
    )
  }

  const { crise, resto } = arrumarCartao(sobre.linhas)
  const duasColunas = crise.length > 0 && resto.length > 0
  return (
    <Folha como="article" className={css.sobre} aria-labelledby={id}>
      <header className={css.sobreCab}>
        <h2 id={id} className={css.sobreTitulo}>
          Sobre a criança
        </h2>
        {/* A data vai dentro do selo, como no cartão da linha do tempo */}
        <Selo tipo="familia">
          {sobre.escritoEm
            ? `${OUTROS_SELOS.informadoPelaFamilia} em ${dataCurta(isoLocal(new Date(sobre.escritoEm)))}`
            : OUTROS_SELOS.informadoPelaFamilia}
        </Selo>
      </header>
      <div className={[css.sobreCorpo, duasColunas ? null : css.umaColuna].filter(Boolean).join(' ')}>
        {crise.length > 0 ? <LinhasDoSobre linhas={crise} className={css.crise} /> : null}
        {resto.length > 0 ? <LinhasDoSobre linhas={resto} className={css.resto} classeDoTexto={css.livre} /> : null}
      </div>
    </Folha>
  )
}

interface PropsDoCartaoDoAviso {
  aviso: AvisoDoModelo
  aceso: boolean
  nestaAbertura: CientesDestaAbertura
  telefone: boolean
  marcando?: boolean
  falha?: unknown
  aoMarcar?: () => void
}

/** Um aviso: de quem e quando, o texto e "Marcar ciente", ou quando esta conta marcou. */
function CartaoDoAviso({ aviso, aceso, nestaAbertura, telefone, marcando, falha, aoMarcar }: PropsDoCartaoDoAviso) {
  const id = useId()
  const porMarcar = pedeCiente(aviso, nestaAbertura)
  const marcadoAgora = nestaAbertura.has(aviso.id) && !porMarcar
  const visto = !porMarcar && !marcadoAgora
  const quando = horaDoCiente(aviso, nestaAbertura)
  const deQuem = DE_QUEM[aviso.origem]
  const textoDaFalha = falha === undefined ? null : textoDoErro(falha, 'escola')
  const frase = useRef<HTMLParagraphElement | null>(null)
  // "Marcar ciente" some quando o ciente é marcado: o foco que estava nele iria para o alto da página. Ele vai para a
  // frase que entrou no lugar ("Você marcou ciente hoje às 8h12"), e quem usa teclado continua dali.
  useEffect(() => {
    if (!marcadoAgora) return
    const ativo = document.activeElement
    if (ativo && ativo !== document.body && ativo.isConnected) return
    frase.current?.focus({ preventScroll: true })
  }, [marcadoAgora])
  return (
    <Folha
      como="article"
      nova={aceso}
      className={[css.aviso, visto ? css.visto : null].filter(Boolean).join(' ')}
      aria-labelledby={id}
    >
      <div className={css.avisoCorpo}>
        <h2 id={id} className={css.avisoDe}>
          {deQuem}
          <span>, {quandoChegou(aviso.criadoEm)}</span>
        </h2>
        <p className={css.avisoMsg}>{aviso.texto}</p>
        {porMarcar && !telefone ? (
          <p className={css.avisoNota}>Ao marcar ciente, quem escreveu o aviso e a família veem a hora.</p>
        ) : null}
        {marcadoAgora && !telefone ? (
          <p className={css.avisoNota}>Quem escreveu o aviso e a família veem a hora em que você marcou.</p>
        ) : null}
        {textoDaFalha ? (
          <Aviso tom="falha" titulo="O ciente não foi marcado." className={css.avisoFalha}>
            {textoDaFalha.titulo}. {textoDaFalha.oQueFazer}
          </Aviso>
        ) : null}
      </div>
      {porMarcar ? (
        <Botao
          className={css.marcar}
          variante={aceso ? 'principal' : 'contorno'}
          cheio={telefone}
          alto={telefone}
          carregando={marcando}
          textoCarregando="Marcando"
          aria-label={`Marcar ciente do ${minusculaInicial(deQuem)}`}
          onClick={aoMarcar}
        >
          Marcar ciente
        </Botao>
      ) : temCiente(aviso, nestaAbertura) ? (
        <p className={[css.ciente, marcadoAgora ? comum.entra : null].filter(Boolean).join(' ')} ref={frase} tabIndex={-1}>
          Você marcou ciente
          {quando ? <span> {quandoMarcou(quando)}</span> : null}
          {telefone ? '.' : null}
        </p>
      ) : null}
      {marcadoAgora && telefone ? <p className={css.avisoNota}>Quem escreveu o aviso e a família veem essa hora.</p> : null}
    </Folha>
  )
}

interface PropsDasObservacoes {
  observacoes: Observacao[]
  novaObservacao: string
  principal: boolean
  guardada: ObservacaoGuardada['observacaoGuardada'] | null
  telefone: boolean
}

/** As observações desta conta: as mais recentes, "Nova observação" e "Ver todas". No telefone, só a vazia. */
function Observacoes({ observacoes, novaObservacao, principal, guardada, telefone }: PropsDasObservacoes) {
  const id = useId()
  const total = observacoes.length
  return (
    <section aria-labelledby={id}>
      <div className={css.obsCab}>
        <h2 id={id} className={css.obsTitulo}>
          As observações que você escreveu
        </h2>
        {telefone ? null : (
          <>
            <LinkBotao to={novaObservacao} variante={principal ? 'principal' : 'contorno'}>
              Nova observação
            </LinkBotao>
            {total > OBSERVACOES_NA_CASA ? (
              <LinkBotao
                to={`${novaObservacao}?ver=todas`}
                variante="neutro"
                aria-label={`Ver todas as ${total} observações que você escreveu`}
              >
                Ver todas as {total}
              </LinkBotao>
            ) : null}
            {guardada ? <p className={css.guardou}>Observação guardada às {hora(guardada.em)}.</p> : null}
          </>
        )}
      </div>
      {total === 0 ? (
        <p className={css.obsVazia}>
          {telefone
            ? 'Nenhuma ainda. Só você e os responsáveis pela criança leem o que você escrever.'
            : 'Nenhuma observação ainda. Só você e os responsáveis pela criança leem o que você escrever aqui.'}
        </p>
      ) : (
        <div className={css.obsLista}>
          {observacoes.slice(0, OBSERVACOES_NA_CASA).map((o) => (
            <Nota key={o.id} observacao={o} nova={o.id === guardada?.id} />
          ))}
        </div>
      )}
    </section>
  )
}

/** A rota da escola respondeu "não encontrado": acesso encerrado ou endereço errado. A tela não diz qual. */
function NaoEncontradoNaCasa({ telefone }: { telefone: boolean }) {
  return (
    <div className={css.pagina}>
      <Fio x={telefone ? 28 : X_DO_FIO_DA_ESCOLA - INICIO_DA_LISTA}>
        <FioItem estado="aceso" fim py={telefone ? 16 : 22} className={css.item}>
          <div className={css.naoAchou}>
            <h2 className={css.naoAchouTitulo}>{NAO_ENCONTRADO.titulo}</h2>
            <p className={css.naoAchouTexto}>{NAO_ENCONTRADO.oQueFazer}</p>
            <p className={css.naoAchouApoio}>Se você acompanha uma criança por aqui, ela está na lista de crianças da sua conta.</p>
            <LinkBotao to="/criancas" className={css.naoAchouAcao}>
              Ver a lista de crianças
            </LinkBotao>
          </div>
        </FioItem>
      </Fio>
    </div>
  )
}
