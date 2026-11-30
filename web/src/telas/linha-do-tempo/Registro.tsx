// O registro aberto (maquetes/30-linha-do-tempo.html, registro-c, registro-t e manual-c): à esquerda o papel no
// visor (ou o lugar dele, quando a página não abre para quem olha); à direita o que o documento e o item da linha do
// tempo trazem, sem valor de exame: quem enviou, as datas, o que ele pede, "Ver os exames" e baixar a cópia.
// Leituras: o documento e a página. O item vem da linha do tempo já buscada (no endereço aberto direto, ela é buscada).
import { useRef, useState, type ReactNode } from 'react'
import { useParams } from 'react-router'
import { useDocumento, useImagemDaPagina, useLinhaDoTempo } from '../../api/consultas.ts'
import { ehErroDaApi } from '../../api/erros.ts'
import type { CriancaDaLista, Documento, QuemEnviou, Registro as RegistroDaLinha } from '../../api/modelos.ts'
import { dataCurta, tituloDoLaudo } from '../../dominio/formatar.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { useRolaPorDentro } from '../../estilo/rolagem.ts'
import { useCriancaDaRota } from '../../moldura/Sessao.tsx'
import { BotaoDeBaixar } from '../../moldura/Baixar.tsx'
import { useAjustarTopo, useFioDaCasa, useFioDaColuna } from '../../moldura/topoDaCasa.ts'
import { ACOES } from '../../textos/comuns.ts'
import { NAO_ENCONTRADO, textoDoErro } from '../../textos/erros.ts'
import { OUTROS_SELOS } from '../../textos/selos.ts'
import { DETALHE_DO_DOCUMENTO } from '../../textos/situacoes.ts'
import { Botao, Fio, FioItem, FioPasso, Folha, LinkBotao, Selo, Selos, Visor } from '../../ui/index.ts'
import { acaoDoRegistroAberto, diaDe, quemConferiuNoRegistro, selosNaLinha, tituloCurto } from './regras.ts'
import css from './tarefa.module.css'

/** No computador, o fio da tarefa passa 36 px antes da coluna (em x = 736 no quadro de 1440), como no laudo. */
const FIO_NA_COLUNA = -36

export default function Registro() {
  const { crianca } = useCriancaDaRota()
  const { documentId } = useParams()
  if (!crianca || !documentId) return null
  return <RegistroAberto key={documentId} crianca={crianca} documentId={documentId} />
}

function plural(n: number, um: string, varios: string): string {
  return `${n} ${n === 1 ? um : varios}`
}

/** "por você, Dra. Iolanda Ferraz Quintal, verificado", "pela família", "por Taíssa Moreira Valente, não verificado". */
function quemEnviouPorExtenso(quem: QuemEnviou | null, daFamilia: boolean): ReactNode {
  if (!quem) return daFamilia ? 'pela família' : null
  const selo = (
    <span className={quem.verificado ? css.verificado : css.naoVerificado}>{quem.verificado ? 'verificado' : 'não verificado'}</span>
  )
  if (quem.ehVoce) {
    return quem.nome ? (
      <>
        por você, {quem.nome}, {selo}
      </>
    ) : (
      'por você'
    )
  }
  if (daFamilia || quem.grupo === 'familia') return 'pela família'
  return quem.nome ? (
    <>
      por {quem.nome}, {selo}
    </>
  ) : null
}

/** As frases da ficha: a data do documento e o que aconteceu com ele. Nada de valor de exame. */
function frasesDaFicha(registro: RegistroDaLinha | null, doc: Documento, verExames: boolean, telefone: boolean): string[] {
  const frases: string[] = []
  if (registro?.tipo === 'manual' && registro.dataDoDocumento) {
    const quem = registro.enviadoPor.ehVoce ? 'você' : (registro.enviadoPor.nome ?? (registro.origem === 'familia' ? 'a família' : 'quem enviou'))
    frases.push(`Data do documento: ${dataCurta(registro.dataDoDocumento)}, informada por ${quem}.`)
    frases.push('Sem leitura automática: o sistema não leu este documento, e nada dele vai para os gráficos de exame.')
    return telefone ? frases.slice(0, 1) : frases
  }
  if (doc.dataColeta) {
    frases.push(
      doc.dataLiberacao && !telefone
        ? `Coleta em ${dataCurta(doc.dataColeta)} e liberação do laudo em ${dataCurta(doc.dataLiberacao)}, como o leitor leu no cabeçalho.`
        : `Coleta em ${dataCurta(doc.dataColeta)}, como o leitor leu no cabeçalho.`,
    )
  }
  if (telefone) return frases
  const paginas = doc.totalDePaginas ? `${plural(doc.totalDePaginas, 'página', 'páginas')}.` : ''
  switch (doc.status) {
    case 'conferido':
      frases.push(`${paginas}${verExames ? ' Os valores conferidos estão em Exames.' : ''}`.trim())
      break
    case 'aguardando_conferencia':
      frases.push(`${paginas} Os valores entram em Exames quando ${doc.enviadoPorVoce ? 'você confirmar' : 'quem enviou confirmar'} o laudo.`.trim())
      break
    case 'sem_leitura_automatica':
      frases.push('O leitor não leu este documento. Ele entra na linha do tempo com a data e o tipo informados à mão.')
      break
    case 'nao_confirmado':
      frases.push(DETALHE_DO_DOCUMENTO.nao_confirmado ?? '')
      break
    default:
      if (doc.emAndamento) frases.push(`${paginas} O leitor ainda está lendo.`.trim())
  }
  return frases.filter(Boolean)
}

function RegistroAberto({ crianca, documentId }: { crianca: CriancaDaLista; documentId: string }) {
  const childId = crianca.id
  const telefone = useArranjo() === 'telefone'
  const { x } = useFioDaCasa()
  const doc = useDocumento(documentId, childId)
  const linha = useLinhaDoTempo(childId)
  const registro = linha.data?.registros.find((r) => r.documentId === documentId) ?? null
  const [pagina, setPagina] = useState(1)

  const dados = doc.data
  const titulo =
    registro?.titulo ?? (dados?.laboratorio ? tituloDoLaudo(dados.laboratorio) : dados ? 'Documento enviado' : 'Registro')
  const laboratorio = registro?.laboratorio ?? dados?.laboratorio ?? null
  const aMao = registro?.tipo === 'manual'
  const comPapel = !telefone && dados !== undefined
  // A pipa cai no fio da coluna medido: o registro tem a mesma geometria do laudo em qualquer largura.
  const { coluna: fioDaColuna, x: xDoFio } = useFioDaColuna<HTMLElement>(!telefone, FIO_NA_COLUNA)
  useAjustarTopo({
    apoio: telefone ? tituloCurto(titulo, laboratorio) : aMao ? `${titulo}, registro à mão` : titulo,
    naJanela: comPapel,
    xDoFio,
  })
  const coluna = useRef<HTMLDivElement | null>(null)
  const colunaRola = useRolaPorDentro(coluna, comPapel)

  const podeAbrir = dados?.podeAbrir ?? false
  const temImagem = dados !== undefined && !['recebido', 'limpando', 'recusado', 'indisponivel_no_motor'].includes(dados.status)
  const imagem = useImagemDaPagina(documentId, pagina, podeAbrir && temImagem)
  const xDaColuna = telefone ? x : FIO_NA_COLUNA

  if (!dados) {
    const erro = doc.error
    const naoEncontrado = ehErroDaApi(erro) && erro.tipo === 'nao_encontrado'
    const texto = naoEncontrado ? NAO_ENCONTRADO : erro ? textoDoErro(erro) : null
    return (
      <div className={css.tarefa}>
        <div className={telefone ? css.fioNoTelefone : css.coluna}>
          <Fio x={xDaColuna} ref={fioDaColuna}>
            {texto ? (
              <FioItem estado="futuro" fim py={telefone ? 30 : 38} className={css.item}>
                <Folha como="section" className={css.falha} aria-labelledby="registro-falha">
                  <h2 id="registro-falha">{naoEncontrado ? texto.titulo : 'Não deu para abrir este registro'}</h2>
                  <p>{naoEncontrado ? texto.oQueFazer : `${texto.titulo}. ${texto.oQueFazer}`}</p>
                  <div className={css.acoesDaFalha}>
                    {naoEncontrado ? null : <Botao onClick={() => void doc.refetch()}>{ACOES.tentarDeNovo}</Botao>}
                    <LinkBotao to={`/c/${childId}`} variante={naoEncontrado ? 'principal' : 'contorno'}>
                      {ACOES.voltarALinhaDoTempo}
                    </LinkBotao>
                  </div>
                </Folha>
              </FioItem>
            ) : (
              <FioItem estado="aceso" fim py={12} className={css.item}>
                <p className={css.buscando} role="status">
                  Buscando o registro
                </p>
              </FioItem>
            )}
          </Fio>
        </div>
      </div>
    )
  }

  const daFamilia = (registro?.origem ?? dados.origem) === 'familia'
  const situacao = registro?.situacao ?? null
  const selos = registro ? selosNaLinha(registro) : []
  const quem = quemEnviouPorExtenso(registro?.enviadoPor ?? null, daFamilia)
  const conferido = dados.status === 'conferido'
  const ehLaudo = registro?.tipo !== 'manual'

  // O que o registro pede de quem olha, pela situação do documento (laudo em leitura ou já conferido não pede conferir).
  const acaoPedida = acaoDoRegistroAberto(registro, dados)
  const verExames = crianca.pode.verExames && conferido && ehLaudo

  const passoDaEntrada = (() => {
    const fimDoPasso = { fim: true, py: 13, className: css.passo }
    if (conferido || situacao === 'manual') {
      const entrou = registro ? dataCurta(diaDe(registro.enviadoEm)) : dataCurta(diaDe(dados.enviadoEm))
      const detalhe =
        situacao === 'manual'
          ? registro?.enviadoPor.ehVoce
            ? 'com a data e o tipo que você informou'
            : 'com a data e o tipo informados por quem enviou'
          : registro
            ? quemConferiuNoRegistro(registro)
            : null
      return <FioPasso {...fimDoPasso} titulo={`Entrou na linha do tempo em ${entrou}`} detalhe={detalhe} />
    }
    if (dados.status === 'nao_confirmado') {
      return <FioPasso {...fimDoPasso} estado="futuro" titulo="Não entrou em Exames" detalhe={DETALHE_DO_DOCUMENTO.nao_confirmado} />
    }
    if (dados.emAndamento) {
      return <FioPasso {...fimDoPasso} estado="futuro" titulo="O leitor está lendo" detalhe="Os valores aparecem para conferir quando a leitura terminar." />
    }
    if (dados.status === 'sem_leitura_automatica') {
      return <FioPasso {...fimDoPasso} estado="futuro" titulo="Ainda não entrou na linha do tempo" detalhe="Falta o registro à mão, com a data e o tipo." />
    }
    return (
      <FioPasso
        {...fimDoPasso}
        estado="futuro"
        titulo="Ainda não entrou em Exames"
        detalhe={dados.enviadoPorVoce ? 'Entra quando você confirmar o laudo.' : 'Entra quando quem enviou confirmar o laudo.'}
      />
    )
  })()

  const ficha = (
    <Folha como="section" className={css.ficha} aria-labelledby="registro-titulo">
      <h2 id="registro-titulo">{titulo}</h2>
      {selos.length > 0 ? (
        <Selos className={css.selos}>
          {selos.map((s) =>
            s === 'lendo' ? (
              <Selo key={s} tipo="lendo">
                {OUTROS_SELOS.lendo}
              </Selo>
            ) : (
              <Selo key={s} codigo={s} />
            ),
          )}
        </Selos>
      ) : null}
      {frasesDaFicha(registro, dados, crianca.pode.verExames, telefone).map((frase) => (
        <p key={frase}>{frase}</p>
      ))}
    </Folha>
  )

  const papel = podeAbrir ? (
    <Visor
      className={css.visor}
      chave={documentId}
      src={imagem.data ?? null}
      alt={`${titulo}, página ${pagina}, como foi guardado`}
      pagina={pagina}
      totalDePaginas={dados.totalDePaginas ?? 1}
      aoTrocarPagina={setPagina}
      dica="Arraste o papel para ver o resto."
      falha={imagem.isError ? `${textoDoErro(imagem.error).titulo}. ${textoDoErro(imagem.error).oQueFazer}` : undefined}
    />
  ) : (
    // O lugar do papel diz só que ele não abre: a tela não afirma regra de acesso (quem abre depende do perfil e do
    // back, e pedir a liberação à família nem sempre adianta), como em Exames.
    <section className={css.semPapel} aria-labelledby="registro-sem-papel">
      <h2 id="registro-sem-papel">A página não abre para a sua conta</h2>
    </section>
  )

  const acoes =
    acaoPedida || verExames || dados.podeBaixar ? (
      <div className={css.depois}>
        {acaoPedida ? (
          <LinkBotao to={`/c/${childId}/laudo/${documentId}`} cheio={telefone} alto={telefone}>
            {acaoPedida}
          </LinkBotao>
        ) : null}
        {verExames ? (
          <LinkBotao to={`/c/${childId}/exames`} variante={acaoPedida ? 'contorno' : 'principal'} cheio={telefone} alto={telefone && !acaoPedida}>
            Ver os exames
          </LinkBotao>
        ) : null}
        {dados.podeBaixar ? (
          <>
            <BotaoDeBaixar
              oQue={{ tipo: 'laudo', documentId }}
              rotulo="Baixar a cópia"
              titulo="Baixar a cópia do laudo"
              cheio={telefone}
              className={css.baixarNaFila}
            />
            <p className={css.meta}>Para baixar, mandamos um código por SMS.</p>
          </>
        ) : null}
      </div>
    ) : null

  const passoDoEnvio = (
    <FioPasso py={13} className={css.passo} titulo={`Enviado em ${dataCurta(diaDe(dados.enviadoEm))}`} detalhe={quem ?? undefined} />
  )

  if (telefone) {
    return (
      <div className={css.tarefa}>
        <Fio x={x} entre={14} className={css.fioNoTelefone}>
          <FioItem estado="semPonto" className={css.lupa}>
            {papel}
          </FioItem>
          <FioItem py={30} className={css.item}>
            {ficha}
          </FioItem>
          {passoDoEnvio}
          {passoDaEntrada}
        </Fio>
        {acoes}
      </div>
    )
  }
  return (
    <div className={`${css.tarefa} ${css.naJanela}`}>
      {papel}
      <div
        ref={coluna}
        className={css.coluna}
        {...(colunaRola ? { tabIndex: 0, role: 'region', 'aria-label': 'O registro e o que fazer com ele' } : {})}
      >
        <Fio x={xDaColuna} entre={24} ref={fioDaColuna}>
          <FioItem estado="semPonto">{ficha}</FioItem>
          {passoDoEnvio}
          {passoDaEntrada}
        </Fio>
        {acoes}
      </div>
    </div>
  )
}
