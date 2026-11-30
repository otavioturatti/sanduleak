// Um registro pendurado no fio (maquetes/30-linha-do-tempo.html): a data ao lado do fio, a miniatura da primeira
// página no ponto de cada laudo que quem olha pode abrir, e a folha com o título (link), quem enviou e os selos.
// O registro da vez é a folha grande, com o único botão principal da tela. O recusado fica no lugar dele, com o selo,
// o motivo e "Enviar outro arquivo" ao lado. Nenhum valor de exame aparece aqui.
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import type { Registro, SeloDoRegistro } from '../../api/modelos.ts'
import { dataCurta } from '../../dominio/formatar.ts'
import { textoDaRecusa } from '../../textos/recusas.ts'
import { OUTROS_SELOS } from '../../textos/selos.ts'
import { FioData, FioItem, Folha, LinkBotao, Miniatura, Selo, Selos } from '../../ui/index.ts'
import css from './linhaDoTempo.module.css'
import {
  acaoDoRegistroDaVez,
  dataNoFio,
  destinoDoRegistro,
  diaDe,
  esperaQuemOlha,
  metaDoRegistro,
  metaDoRegistroDaVez,
  mostraMiniatura,
  selosNaLinha,
  situacaoDoRegistroDaVez,
  tituloDoRecusado,
  type Olhar,
  type PedacoDaMeta,
} from './regras.ts'

/** O id do item no fio: a linha do que espera e o aviso do topo encolhido levam até ele. */
export function idDoRegistro(documentId: string): string {
  return `reg-${documentId}`
}

function seloDaLinha(selo: SeloDoRegistro | 'lendo'): ReactNode {
  if (selo === 'lendo') {
    return (
      <Selo key={selo} tipo="lendo">
        {OUTROS_SELOS.lendo}
      </Selo>
    )
  }
  return <Selo key={selo} codigo={selo} />
}

/** A meta em pedaços: o selo de quem enviou em negrito, e a quebra só quando há botão ao lado. */
function Meta({ pedacos, comLado }: { pedacos: PedacoDaMeta[]; comLado: boolean }) {
  return (
    <p className={css.meta}>
      {pedacos.map((p, i) => {
        if (typeof p === 'string') return p
        if ('quebra' in p) return comLado ? <br key={i} /> : ' '
        return p.selo === 'verificado' ? (
          <span key={i} className={css.verificado}>
            verificado
          </span>
        ) : (
          <span key={i} className={css.naoVerificado}>
            não verificado
          </span>
        )
      })}
    </p>
  )
}

/**
 * A ação ao lado dos selos, de contorno: a do registro que espera quem olha, quando ele não é o da vez, e
 * "Enviar outro arquivo" no recusado (que não espera ninguém: é só o caminho de mandar de novo).
 */
function acaoAoLado(registro: Registro, childId: string, podeEnviar: boolean): { texto: string; para: string } | null {
  if (registro.situacao === 'recusado') return podeEnviar ? { texto: acaoDoRegistroDaVez(registro), para: `/c/${childId}/enviar` } : null
  if (!esperaQuemOlha(registro)) return null
  return { texto: acaoDoRegistroDaVez(registro), para: destinoDoRegistro(registro, childId) }
}

export interface PropsDoItemDaLinha {
  registro: Registro
  olhar: Olhar
  childId: string
  /** O registro da vez: ponto aceso, folha grande, o único botão principal. */
  daVez: boolean
  telefone: boolean
  /** O ano embaixo da data (no histórico longo o ano vai no separador). */
  comAno: boolean
  /** A lista segue a data do documento (back corrigido): o que ainda não tem data mostra o dia do envio. */
  ordenada: boolean
  /** O fio acaba neste ponto. */
  fim?: boolean
  /** Onde a folha começa (o fio passa antes dela). */
  recuo: number
  /** Quem olha pode enviar documento ("Enviar outro arquivo" no recusado). */
  podeEnviar: boolean
}

/**
 * A folha, a miniatura e o ponto do fio respondem juntos ao mouse, ao teclado e ao toque: a folha abre (`Folha abre`)
 * e os dois links que levam ao registro levam `data-abre` (src/ui/LEIA.md, "A linguagem de interação").
 */
export function ItemDaLinha({ registro: r, olhar, childId, daVez, telefone, comAno, ordenada, fim, recuo, podeEnviar }: PropsDoItemDaLinha) {
  const mini = mostraMiniatura(r)
  const diaDoEnvio = diaDe(r.enviadoEm)
  const enviadoHoje = diaDoEnvio === olhar.hoje
  // Sem data de documento (lendo, recusado, de outra pessoa ainda sem conferência): o dia em que entrou.
  const semDataDoDocumento = ordenada && r.dataDoDocumento === null
  const data = dataNoFio(r.dataNoFio)
  const principal = semDataDoDocumento ? (enviadoHoje ? 'hoje' : dataNoFio(diaDoEnvio).dia) : data.dia
  // Na ordem de entrada (back de hoje), o dia no fio é o do envio: o de hoje diz que é hoje.
  const anoNoFio = !ordenada && r.dataNoFio === olhar.hoje ? `${data.ano}, hoje` : data.ano
  const apoio = semDataDoDocumento ? 'enviado' : comAno ? anoNoFio : undefined
  const dataNoTelefone = semDataDoDocumento ? (enviadoHoje ? 'Enviado hoje' : `Enviado em ${dataCurta(diaDoEnvio)}`) : `${data.dia} ${data.ano}`
  const verOLaudo = `/c/${childId}/registro/${r.documentId}`
  const destino = daVez ? verOLaudo : destinoDoRegistro(r, childId)

  return (
    <FioItem
      id={idDoRegistro(r.documentId)}
      tabIndex={-1}
      estado={daVez ? 'aceso' : 'normal'}
      fim={fim}
      py={telefone ? 12 : daVez ? 37 : 30}
      className={css.item}
      style={telefone ? undefined : { paddingLeft: recuo }}
    >
      {telefone ? (
        <p className={css.dataNoTelefone}>
          <span>{dataNoTelefone}</span>
        </p>
      ) : (
        <FioData principal={principal} apoio={apoio} className={css.data} />
      )}
      {!telefone && mini ? (
        <Link to={destino} data-abre="" tabIndex={-1} aria-hidden="true" className={css.pendurada}>
          <Miniatura src={r.miniatura} alt="" />
        </Link>
      ) : null}
      {daVez ? (
        <FolhaDaVez registro={r} olhar={olhar} childId={childId} telefone={telefone} mini={mini} />
      ) : (
        <FolhaDoRegistro
          registro={r}
          olhar={olhar}
          childId={childId}
          telefone={telefone}
          mini={mini}
          destino={destino}
          podeEnviar={podeEnviar}
        />
      )}
    </FioItem>
  )
}

interface PropsDaFolha {
  registro: Registro
  olhar: Olhar
  childId: string
  telefone: boolean
  mini: boolean
}

function FolhaDoRegistro({
  registro: r,
  olhar,
  childId,
  telefone,
  mini,
  destino,
  podeEnviar,
}: PropsDaFolha & { destino: string; podeEnviar: boolean }) {
  const acao = acaoAoLado(r, childId, podeEnviar)
  const selos = selosNaLinha(r)
  const recusa = r.situacao === 'recusado' ? textoDaRecusa(r.recusa) : null
  // Com botão ou com dois selos ao lado, o título fica com a linha de cima inteira e os selos descem para o pé da
  // folha: o título não quebra em duas linhas numa folha e em uma na vizinha, do mesmo tipo.
  const comLado = !telefone && (acao !== null || selos.length > 1)
  const selosNaFolha = selos.length > 0 ? <Selos className={css.selos}>{selos.map(seloDaLinha)}</Selos> : null
  const botao = acao ? (
    <LinkBotao variante="contorno" to={acao.para} cheio={telefone} className={css.acima}>
      {acao.texto}
    </LinkBotao>
  ) : null
  const texto = (
    <div className={css.textoDoRegistro}>
      <h3 className={css.titulo}>
        <Link to={destino} data-abre="">
          {recusa ? tituloDoRecusado(r, olhar) : r.titulo}
        </Link>
      </h3>
      <Meta pedacos={metaDoRegistro(r, olhar)} comLado={comLado && acao !== null} />
      {recusa ? (
        <p className={css.motivo}>
          {recusa.problema} {recusa.oQueFazer}
        </p>
      ) : null}
    </div>
  )

  if (telefone) {
    return (
      <Folha como="article" abre className={[css.registro, mini ? css.comMini : null].filter(Boolean).join(' ')}>
        {mini ? <Miniatura src={r.miniatura} alt="" className={css.miniNoTelefone} /> : null}
        {texto}
        {selosNaFolha}
        {botao}
      </Folha>
    )
  }
  return (
    <Folha como="article" abre className={[css.registro, comLado ? css.comLado : null].filter(Boolean).join(' ')}>
      {texto}
      {comLado ? (
        <div className={css.lado}>
          {selosNaFolha}
          {botao}
        </div>
      ) : (
        selosNaFolha
      )}
    </Folha>
  )
}

function FolhaDaVez({ registro: r, olhar, childId, telefone, mini }: PropsDaFolha) {
  const paraAcao = destinoDoRegistro(r, childId)
  // O laudo da família que espera a médica: o papel e os valores já foram conferidos pela família.
  const selos: (SeloDoRegistro | 'lendo')[] = r.podeConferirTambem ? ['enviado_pela_familia'] : selosNaLinha(r)

  if (telefone) {
    return (
      <Folha como="article" nova className={[css.registro, css.novo, mini ? css.comMini : null].filter(Boolean).join(' ')}>
        {mini ? <Miniatura src={r.miniatura} alt="" className={css.miniNoTelefone} /> : null}
        <div className={css.textoDoRegistro}>
          <h3 className={css.titulo}>{r.titulo}</h3>
          <p className={css.meta}>{metaDoRegistroDaVez(r, olhar, true)}</p>
        </div>
        <Selos className={css.selos}>{selos.map(seloDaLinha)}</Selos>
        <LinkBotao to={paraAcao} cheio alto className={css.acima}>
          {acaoDoRegistroDaVez(r)}
        </LinkBotao>
      </Folha>
    )
  }
  return (
    <Folha como="article" nova className={[css.registro, css.novo].join(' ')}>
      <div>
        <h3 className={css.titulo}>{r.titulo}</h3>
        <p className={css.meta}>{metaDoRegistroDaVez(r, olhar)}</p>
        <p className={css.situacao}>
          {selos.map(seloDaLinha)}
          {situacaoDoRegistroDaVez(r)}
        </p>
        <div className={css.acoes}>
          <LinkBotao to={paraAcao}>{acaoDoRegistroDaVez(r)}</LinkBotao>
          {r.podeAbrir ? (
            <LinkBotao variante="contorno" to={`/c/${childId}/registro/${r.documentId}`}>
              Ver o laudo
            </LinkBotao>
          ) : null}
        </div>
      </div>
    </Folha>
  )
}
