// A coluna da direita da casa da criança (embaixo da lista, no telefone): o cartão "Sobre a criança", os nomes dos
// exames, as observações da escola para a família e os avisos do nível essencial. Cada parte faz a sua leitura e
// aparece quando o dado chega, sem esqueleto. Nenhuma parte mostra valor de exame.
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { aoSair } from '../../api/aoSair.ts'
import { useAvisos, useExames, useMarcarCiente, useObservacoes, useSobre } from '../../api/consultas.ts'
import type { Aviso as AvisoDoModelo, LinhaDoSobre } from '../../api/modelos.ts'
import { comMaiuscula, dataCurta } from '../../dominio/formatar.ts'
import comum from '../../estilo/comum.module.css'
import { ACOES } from '../../textos/comuns.ts'
import { textoDoErro } from '../../textos/erros.ts'
import { OUTROS_SELOS } from '../../textos/selos.ts'
import { Aviso, Botao, Folha, LinhasDoSobre, LinkBotao, Selo } from '../../ui/index.ts'
import css from './linhaDoTempo.module.css'
import { diaDe, horaDe } from './regras.ts'

/** Uma parte da coluna que não veio: o que houve, sem interromper quem lê a lista. */
export function FalhaPequena({ titulo, erro, aoTentarDeNovo }: { titulo: string; erro: unknown; aoTentarDeNovo: () => void }) {
  return (
    <Aviso
      tom="falha"
      role="status"
      className={css.falhaPequena}
      titulo={titulo}
      acoes={
        <Botao variante="neutro" onClick={aoTentarDeNovo}>
          {ACOES.tentarDeNovo}
        </Botao>
      }
    >
      {textoDoErro(erro).oQueFazer}
    </Aviso>
  )
}

export interface PropsDoCartaoSobre {
  linhas: readonly LinhaDoSobre[]
  /** Instante da versão, para "Informado pela família em 20/11/2026". Nulo: a prévia de quem ainda escreve. */
  escritoEm: string | null
  /** Nível do título: h2 na linha do tempo; h3 na prévia, embaixo de "Como fica no cartão". */
  nivel?: 'h2' | 'h3'
  /** "Atualizar", no canto, para a família. */
  acao?: ReactNode
  /** O que aparece sem nenhuma linha escrita. */
  vazio?: ReactNode
  /** Uma frase embaixo do selo: "Guardado às 14h20.", na volta de quem escreveu. */
  nota?: ReactNode
  className?: string
}

/** O cartão "Sobre a criança": o texto que a família escreveu, sem nada inferido. */
export function CartaoSobre({ linhas, escritoEm, nivel: Titulo = 'h2', acao, vazio, nota, className }: PropsDoCartaoSobre) {
  const id = useId()
  const semTexto = linhas.length === 0
  return (
    <Folha
      como="section"
      aria-labelledby={id}
      className={[css.sobre, semTexto ? css.semTexto : null, className].filter(Boolean).join(' ')}
    >
      <Titulo id={id}>Sobre a criança</Titulo>
      {acao}
      {semTexto ? (
        vazio
      ) : (
        <>
          <Selo tipo="familia" className={css.seloDoSobre}>
            {escritoEm ? `${OUTROS_SELOS.informadoPelaFamilia} em ${dataCurta(diaDe(escritoEm))}` : OUTROS_SELOS.informadoPelaFamilia}
          </Selo>
          {nota}
          <LinhasDoSobre linhas={linhas} className={css.linhas} />
        </>
      )}
    </Folha>
  )
}

/** As versões guardadas que já levaram o foco: voltar a esta página pelo histórico não puxa o foco de novo. */
const JA_ANUNCIADOS = new Set<string>()
aoSair(() => JA_ANUNCIADOS.clear())

/** "Guardado às 14h20.": o foco vem para cá uma vez, e o leitor de tela lê a frase ao chegar. */
function Guardado({ em }: { em: string }) {
  const frase = useRef<HTMLParagraphElement | null>(null)
  useEffect(() => {
    if (JA_ANUNCIADOS.has(em)) return
    JA_ANUNCIADOS.add(em)
    frase.current?.focus()
  }, [em])
  return (
    <p ref={frase} tabIndex={-1} role="status" className={css.guardou}>
      Guardado às {horaDe(em)}.
    </p>
  )
}

/**
 * O cartão da criança, lido do back. Só a família escreve; os outros leem. `guardadoEm`: a família acabou de
 * guardar uma versão nova (o instante), e o cartão diz isso no lugar dele.
 */
export function CartaoDaCrianca({
  childId,
  primeiroNome,
  podeEditar,
  guardadoEm = null,
}: {
  childId: string
  primeiroNome: string
  podeEditar: boolean
  guardadoEm?: string | null
}) {
  const sobre = useSobre(childId)
  if (sobre.isPending) return null
  if (sobre.isError) {
    return <FalhaPequena titulo="Não deu para buscar o cartão" erro={sobre.error} aoTentarDeNovo={() => void sobre.refetch()} />
  }
  const para = `/c/${childId}/sobre`
  const { linhas, escritoEm } = sobre.data
  const vazio = podeEditar ? (
    <>
      <p className={css.vazio}>Você ainda não escreveu aqui.</p>
      <p className={css.meta}>
        Escreva o que ajuda a cuidar de {primeiroNome}: como se comunica, o que acalma, o que fazer numa crise. Todos que
        você liberar leem este cartão, inclusive a escola.
      </p>
      <LinkBotao variante="contorno" to={para}>
        Escrever o cartão
      </LinkBotao>
    </>
  ) : (
    <p className={css.vazio}>A família ainda não escreveu aqui.</p>
  )
  return (
    <CartaoSobre
      linhas={linhas}
      escritoEm={escritoEm}
      vazio={vazio}
      nota={guardadoEm ? <Guardado em={guardadoEm} /> : null}
      acao={
        podeEditar && linhas.length > 0 ? (
          <LinkBotao variante="neutro" to={para} className={css.atualizar} aria-label="Atualizar o cartão Sobre a criança">
            Atualizar
          </LinkBotao>
        ) : null
      }
    />
  )
}

/** Os exames da criança, só os nomes, como links para o gráfico. Nunca o valor. */
/** Quantos exames a coluna mostra. Com mais que isso, a lista comprida fazia a página rolar com a esquerda vazia. */
export const EXAMES_NA_COLUNA = 6

/** Os primeiros da coluna: quem já tem gráfico (mais de um valor) vem antes; dentro de cada grupo, a ordem que veio. */
export function primeirosExames<T extends { coletas: number | null; pontos: readonly unknown[] | null }>(exames: readonly T[]): T[] {
  const comGrafico = (e: T) => (e.pontos?.length ?? e.coletas ?? 0) > 1
  return [...exames.filter(comGrafico), ...exames.filter((e) => !comGrafico(e))].slice(0, EXAMES_NA_COLUNA)
}

export function ListaDeExames({ childId }: { childId: string }) {
  const exames = useExames(childId)
  const id = useId()
  if (exames.isPending) return null
  if (exames.isError) {
    return <FalhaPequena titulo="Não deu para buscar os exames" erro={exames.error} aoTentarDeNovo={() => void exames.refetch()} />
  }
  return (
    <section className={css.exames} aria-labelledby={id}>
      <h2 id={id}>Exames</h2>
      {exames.data.length === 0 ? (
        <p>Nenhum ainda. Cada valor conferido fica em Exames; com dois valores, o exame ganha gráfico.</p>
      ) : (
        <>
          <ul>
            {primeirosExames(exames.data).map((exame) => (
              <li key={exame.id} className={css.exameNaColuna}>
                <span className={css.marcador} aria-hidden="true" />
                <Link to={`/c/${childId}/exames/${exame.id}`} data-abre="">
                  {exame.nome}
                </Link>
              </li>
            ))}
          </ul>
          {exames.data.length > EXAMES_NA_COLUNA ? (
            <p className={css.todosOsExames}>
              <Link to={`/c/${childId}/exames`} className={comum.link}>
                Ver os {exames.data.length} exames
              </Link>
            </p>
          ) : null}
        </>
      )}
    </section>
  )
}

/** As observações da escola, para a família: as duas mais recentes e o resto a um clique. */
export function ObservacoesDaEscola({ childId }: { childId: string }) {
  const observacoes = useObservacoes(childId)
  const [todas, setTodas] = useState(false)
  const id = useId()
  const idDaLista = useId()
  if (observacoes.isPending) return null
  if (observacoes.isError) {
    return (
      <FalhaPequena
        titulo="Não deu para buscar as observações da escola"
        erro={observacoes.error}
        aoTentarDeNovo={() => void observacoes.refetch()}
      />
    )
  }
  const lista = [...observacoes.data].sort((a, b) => b.criadaEm.localeCompare(a.criadaEm))
  // Sem nenhuma observação, a parte não aparece: a estrela da escola já diz se alguém da escola cuida.
  if (lista.length === 0) return null
  const mostradas = todas ? lista : lista.slice(0, 2)
  const escola = lista.find((o) => o.autorNome)?.autorNome ?? null
  return (
    <Folha como="section" className={css.obs} aria-labelledby={id}>
      <h2 id={id}>Observações da escola</h2>
      {escola ? <p className={css.meta}>{escola}</p> : null}
      <ol id={idDaLista}>
        {mostradas.map((o) => (
          <li key={o.id}>
            <p className={css.tema}>
              {comMaiuscula(o.tema)}, {dataCurta(diaDe(o.criadaEm))}
            </p>
            <p className={css.obsTexto}>{o.texto}</p>
          </li>
        ))}
      </ol>
      {lista.length > 2 ? (
        <Botao variante="neutro" aria-expanded={todas} aria-controls={idDaLista} onClick={() => setTodas((v) => !v)}>
          {todas ? 'Ver só as 2 mais recentes' : `Ver todas as ${lista.length}`}
        </Botao>
      ) : null}
    </Folha>
  )
}

function deQuem(aviso: AvisoDoModelo): string {
  if (aviso.origem === 'familia') return 'Da família'
  if (aviso.origem === 'escola') return 'Da escola'
  return aviso.autor?.nome ? `De ${aviso.autor.nome}` : 'De alguém da equipe'
}

/** Os avisos de quem tem nível essencial: os que escreveu ou recebeu, ainda abertos. */
export function AvisosParaVoce({ childId }: { childId: string }) {
  const avisos = useAvisos(childId)
  const ciente = useMarcarCiente()
  const id = useId()
  if (avisos.isPending) return null
  if (avisos.isError) {
    return <FalhaPequena titulo="Não deu para buscar os avisos" erro={avisos.error} aoTentarDeNovo={() => void avisos.refetch()} />
  }
  const abertos = avisos.data.filter((a) => a.encerradoEm === null)
  return (
    <section className={css.avisos} aria-labelledby={id}>
      <h2 id={id}>Avisos para você</h2>
      {abertos.length === 0 ? (
        <p>Nenhum agora. Quando a família ou alguém da equipe mandar um aviso para você, ele aparece aqui.</p>
      ) : (
        <ul>
          {abertos.map((a) => (
            <li key={a.id}>
              <div>
                <p className={css.avisoTexto}>{a.texto}</p>
                <p className={css.meta}>
                  {deQuem(a)}, em {dataCurta(diaDe(a.criadoEm))}
                  {a.cienteEm ? `. Ciente em ${dataCurta(diaDe(a.cienteEm))}.` : ''}
                </p>
              </div>
              {a.podeMarcarCiente ? (
                <Botao
                  variante="neutro"
                  carregando={ciente.isPending && ciente.variables.alertId === a.id}
                  textoCarregando="Guardando"
                  onClick={() => ciente.mutate({ childId, alertId: a.id })}
                >
                  Ciente
                </Botao>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {ciente.isError ? (
        <FalhaPequena
          titulo="Não deu para marcar ciente"
          erro={ciente.error}
          aoTentarDeNovo={() => (ciente.variables ? ciente.mutate(ciente.variables) : undefined)}
        />
      ) : null}
    </section>
  )
}
