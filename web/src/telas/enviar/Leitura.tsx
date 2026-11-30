// O documento enviado, antes da conferência (maquetes/10-enviar.html): lendo (o fio sendo fiado até a página em
// leitura), "Ainda lendo" depois de uns 30 s, a espera longa (a tela para de consultar e diz), a recusa do leitor, o
// documento que o leitor não conseguiu ler (registro à mão) e o que não tem mais o que fazer.
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { STATUS_COM_IMAGEM } from '../../../contrato/codigos.ts'
import { useLinhaDoTempo, useRegistrarManual, type EsperaDoDocumento } from '../../api/consultas.ts'
import type { Documento } from '../../api/modelos.ts'
import { hojeMaisEstrito, problemaDaDataInformada } from '../../dominio/envio/conferencia.ts'
import { dataCurta, plural, primeiroNomeDe } from '../../dominio/formatar.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import comum from '../../estilo/comum.module.css'
import { ACOES } from '../../textos/comuns.ts'
import { textoDoErro } from '../../textos/erros.ts'
import { textoDaRecusa } from '../../textos/recusas.ts'
import { DETALHE_DO_DOCUMENTO, lendoAPagina, SITUACAO_DO_DOCUMENTO } from '../../textos/situacoes.ts'
import { OUTROS_SELOS } from '../../textos/selos.ts'
import { Aviso, Botao, Campo, dataDigitadaParaIso, Doca, FioItem, Folha, LinkBotao, Selo, Selos, usePuxarAPipa } from '../../ui/index.ts'
import { Arranjo, type TopoDaTarefa } from './Arranjo.tsx'
import css from './enviar.module.css'
import { quando } from './formato.ts'
import { arquivoDoDocumento } from './noAparelho.ts'
import { Papel } from './Papel.tsx'
import { AGUARDANDO, DESCARTADO, ENCERRADO, ESPERA, LENDO, listaDePaginas, PREVIA, RECUSADO, SEM_LEITURA } from './textos.ts'

/** O topo enquanto o documento ainda não tem laboratório nem data: quando foi enviado e quantas páginas tem. */
export function topoDaLeitura(doc: Documento, nenhumaLida = false): TopoDaTarefa {
  const total = doc.totalDePaginas
  return {
    apoio: `Documento enviado ${quando(doc.enviadoEm)}`,
    apoio2: total === null ? undefined : nenhumaLida ? `${plural(total, 'página', 'páginas')}, ${total === 1 ? 'não lida' : 'nenhuma lida'}` : plural(total, 'página', 'páginas'),
    apoioTelefone: `Enviado ${quando(doc.enviadoEm)}`,
  }
}

function podeVerAPagina(doc: Documento): boolean {
  return doc.podeAbrir && (STATUS_COM_IMAGEM as readonly string[]).includes(doc.status)
}

/** O papel da leitura: a prévia que ficou no aparelho, ou a página do back quando ela já existe. */
function PapelDaLeitura({ doc, className }: { doc: Documento; className?: string }) {
  const [pagina, setPagina] = useState(1)
  const local = arquivoDoDocumento(doc.id)
  return (
    <Papel
      className={className}
      documentId={doc.id}
      local={local}
      pagina={pagina}
      totalDePaginas={doc.totalDePaginas ?? local?.paginas ?? 1}
      aoTrocarPagina={setPagina}
      podeBuscar={podeVerAPagina(doc)}
      podeVer={doc.podeAbrir}
      descricao="do documento enviado"
      semPagina={PREVIA.aindaSemPagina}
    />
  )
}

function PodeSair({ titulo, texto }: { titulo: string; texto: string }) {
  const telefone = useArranjo() === 'telefone'
  return (
    <p className={telefone ? css.depoisTelefone : css.ficar}>
      <strong>{titulo}</strong>
      <span>{texto}</span>
    </p>
  )
}

function Passo({ titulo, meta }: { titulo: string; meta?: string }) {
  return (
    <>
      <strong>{titulo}</strong>
      {meta ? <span className={css.meta}>{meta}</span> : null}
    </>
  )
}

/** "Recebido", "Preparado para a leitura" e as páginas que já passaram pela leitura. */
function passosFeitos(doc: Documento): ReactNode[] {
  const itens: ReactNode[] = [
    <FioItem key="recebido" className={css.passo} py={11} antes={20}>
      <Passo titulo={LENDO.recebido} meta={quando(doc.enviadoEm)} />
    </FioItem>,
  ]
  const preparado = doc.status !== 'recebido' && doc.status !== 'limpando'
  if (preparado) {
    itens.push(
      <FioItem key="preparado" className={css.passo} py={11} antes={20}>
        <Passo titulo={LENDO.preparado} />
      </FioItem>,
    )
  }
  const total = doc.totalDePaginas ?? doc.paginas.length
  for (const pagina of doc.paginas) {
    if (pagina.estado !== 'pronta' && pagina.estado !== 'falhou') continue
    itens.push(
      <FioItem key={`pagina-${pagina.numero}`} className={css.passo} py={11} antes={20}>
        <Passo titulo={`Página ${pagina.numero} de ${total}`} meta={pagina.estado === 'pronta' ? LENDO.lida : LENDO.naoLida} />
      </FioItem>,
    )
  }
  return itens
}

export interface PropsDaLeitura {
  doc: Documento
  espera: EsperaDoDocumento
  esperarMais: () => void
}

/** Lendo: o fio é fiado até a página em leitura; depois de uns 30 s fica inteiro e a linha diz "Ainda lendo". */
export function Lendo({ doc, espera, esperarMais }: PropsDaLeitura) {
  const telefone = useArranjo() === 'telefone'
  const marca = `${doc.status}|${doc.paginas.map((p) => p.estado).join(',')}`
  const [jaFiado, setJaFiado] = useState(false)
  useEffect(() => {
    setJaFiado(false)
    const relogio = window.setTimeout(() => setJaFiado(true), 30_000)
    return () => window.clearTimeout(relogio)
  }, [marca])

  const total = doc.totalDePaginas ?? doc.paginas.length
  const emLeitura = doc.paginas.find((p) => p.estado === 'lendo') ?? null
  const esgotada = espera === 'espera_esgotada'
  const itens = passosFeitos(doc)

  if (emLeitura) {
    itens.push(
      <FioItem
        key={`lendo-${emLeitura.numero}`}
        estado="fiando"
        fim={!esgotada}
        jaFiado={jaFiado || esgotada}
        py={telefone ? 13 : 15}
        antes={telefone ? 52 : 56}
      >
        <div role="status">
          <h3 className={css.emLeituraTitulo}>{lendoAPagina(emLeitura.numero, total, jaFiado || esgotada)}</h3>
          <p className={css.meta}>{LENDO.aoTerminar}</p>
        </div>
      </FioItem>,
    )
    if (esgotada) {
      itens.push(
        <FioItem key="parou" estado="aceso" fim py={telefone ? 27 : 37}>
          <Folha como="article" nova className={css.etapa}>
            <h3 className={css.etapaTitulo}>{LENDO.parouTitulo}</h3>
            <p className={css.texto}>{LENDO.parouTexto}</p>
            <div className={css.acoes}>
              <Botao onClick={esperarMais}>{LENDO.verSeAndou}</Botao>
            </div>
          </Folha>
        </FioItem>,
      )
    }
  } else if (esgotada) {
    itens.push(
      <FioItem key="espera" estado="aceso" fim py={telefone ? 27 : 37}>
        <Folha como="article" nova className={css.etapa}>
          <div className={css.etapaTopo}>
            <h3 className={css.etapaTitulo}>{ESPERA.etapa}</h3>
            <Selo tipo="lendo">{OUTROS_SELOS.aguardandoLeitura}</Selo>
          </div>
          <p className={css.texto}>{ESPERA.texto(doc.totalDePaginas)}</p>
          <p className={css.meta}>{ESPERA.semPrevisao}</p>
          <div className={css.acoes}>
            <Botao onClick={esperarMais}>{ESPERA.botao}</Botao>
          </div>
        </Folha>
      </FioItem>,
    )
  } else {
    const preparando = doc.status === 'recebido' || doc.status === 'limpando'
    itens.push(
      <FioItem key={`proximo-${doc.status}`} estado="futuro" fim py={telefone ? 13 : 15} antes={telefone ? 52 : 56}>
        <div role="status">
          <h3 className={css.emLeituraTitulo}>{preparando ? SITUACAO_DO_DOCUMENTO.limpando : SITUACAO_DO_DOCUMENTO.aguardando_leitura}</h3>
          <p className={css.meta}>{preparando ? DETALHE_DO_DOCUMENTO.limpando : LENDO.aguardandoApoio(doc.totalDePaginas)}</p>
        </div>
      </FioItem>,
    )
  }

  const naoComecou = esgotada && !emLeitura
  return (
    <Arranjo
      topo={topoDaLeitura(doc)}
      titulo={naoComecou ? ESPERA.titulo : LENDO.titulo}
      apoio={naoComecou ? ESPERA.apoio : LENDO.apoio}
      lado={<PapelDaLeitura doc={doc} className={css.visor} />}
      depois={naoComecou ? <PodeSair titulo={ESPERA.voltarDepois} texto={ESPERA.voltarDepoisTexto} /> : <PodeSair titulo={LENDO.podeSair} texto={LENDO.podeSairTexto} />}
    >
      {itens}
    </Arranjo>
  )
}

/** O leitor recusou o arquivo: o motivo, o que fazer, e "Enviar outro arquivo". */
export function Recusado({ doc, childId, podeEnviar }: { doc: Documento; childId: string; podeEnviar: boolean }) {
  const telefone = useArranjo() === 'telefone'
  const recusa = textoDaRecusa(doc.recusa)
  const local = arquivoDoDocumento(doc.id)
  const enviarOutro = podeEnviar ? (
    <LinkBotao to={`/c/${childId}/enviar`} cheio={telefone} alto={telefone}>
      {RECUSADO.enviarOutro}
    </LinkBotao>
  ) : null
  return (
    <Arranjo
      topo={topoDaLeitura(doc)}
      titulo={RECUSADO.titulo}
      apoio={doc.enviadoPorVoce ? RECUSADO.apoio : RECUSADO.apoioDeOutro}
      lado={doc.podeAbrir && local && local.imagens.length > 0 ? <PapelDaLeitura doc={doc} className={css.visor} /> : null}
      doca={
        telefone && enviarOutro ? (
          <Doca tom="claro" ponto="aceso">
            {enviarOutro}
          </Doca>
        ) : undefined
      }
    >
      <FioItem key="recebido" className={css.passo} py={11} antes={20}>
        <Passo titulo={LENDO.recebido} meta={quando(doc.enviadoEm)} />
      </FioItem>
      <FioItem key="motivo" py={telefone ? 27 : 37} fim={!enviarOutro && !telefone}>
        <Folha className={css.etapa}>
          <h3 className={css.etapaTitulo}>{recusa.problema}</h3>
          <p className={css.texto}>{recusa.oQueFazer}</p>
          <p className={css.meta}>{RECUSADO.apagado(telefone)}</p>
        </Folha>
      </FioItem>
      {!telefone && enviarOutro ? (
        <FioItem key="outro" estado="aceso" fim py={34} antes={6} className={`${css.confirmar} ${css.pe}`}>
          {enviarOutro}
        </FioItem>
      ) : null}
    </Arranjo>
  )
}

/** O leitor não conseguiu ler: quem enviou registra tipo e data, uma vez. Nenhum valor de exame entra. */
export function SemLeitura({ doc, childId }: { doc: Documento; childId: string }) {
  const telefone = useArranjo() === 'telefone'
  const linha = useLinhaDoTempo(childId)
  const registrar = useRegistrarManual()
  const puxar = usePuxarAPipa()
  const [tipo, setTipo] = useState('')
  const [data, setData] = useState('')
  const [erro, setErro] = useState<string | null>(null)
  const campoDaData = useRef<HTMLInputElement | null>(null)
  const idDoQueFalta = useId()
  const registro = linha.data?.registros.find((r) => r.documentId === doc.id && r.situacao === 'manual') ?? null

  useEffect(() => {
    if (!registrar.isSuccess) return
    const relogio = window.setTimeout(puxar, 600)
    return () => window.clearTimeout(relogio)
  }, [registrar.isSuccess, puxar])

  const naoLidas = doc.paginas.map((p) => p.numero)
  const passos = (
    [
      <FioItem key="recebido" className={css.passo} py={11} antes={20}>
        <Passo titulo={LENDO.recebido} meta={quando(doc.enviadoEm)} />
      </FioItem>,
      naoLidas.length > 0 ? (
        <FioItem key="nao-lidas" className={css.passo} py={11} antes={20}>
          <Passo titulo={listaDePaginas(naoLidas)} meta={naoLidas.length === 1 ? LENDO.naoLida : LENDO.naoForamLidas} />
        </FioItem>
      ) : null,
    ]
  ).filter(Boolean)

  // Já registrado: o registro como fica na linha do tempo.
  if (registro || registrar.isSuccess) {
    const titulo = registro?.titulo ?? registrar.variables?.tipo ?? ''
    const dia = registro?.dataDoDocumento ?? registrar.variables?.data ?? null
    return (
      <Arranjo topo={topoDaLeitura(doc, true)} titulo={SEM_LEITURA.registradoTitulo} apoio={SEM_LEITURA.registradoApoio}>
        <FioItem key="registro" estado="aceso" pulsa={false} fim py={telefone ? 29 : 35}>
          <Folha como="article" nova className={css.registro}>
            <h3 className={css.registroTitulo}>{titulo}</h3>
            {dia ? <p className={css.meta}>{SEM_LEITURA.registradoMeta(dataCurta(dia))}</p> : null}
            <Selos className={css.selos}>
              <Selo codigo="registrado_a_mao" />
            </Selos>
            <div className={css.acoes}>
              <LinkBotao to={`/c/${childId}`} cheio={telefone} alto={telefone}>
                {SEM_LEITURA.verLinha}
              </LinkBotao>
            </div>
          </Folha>
        </FioItem>
      </Arranjo>
    )
  }

  const iso = dataDigitadaParaIso(data)
  const faltaTipo = tipo.trim() === ''
  const faltaData = iso === null
  const pronto = !faltaTipo && !faltaData
  const falta = faltaTipo && faltaData ? SEM_LEITURA.faltamOsDois : faltaTipo ? SEM_LEITURA.faltaTipo : faltaData ? SEM_LEITURA.faltaData : null
  const enviar = () => {
    if (!pronto || iso === null) return
    const problema = problemaDaDataInformada(iso, hojeMaisEstrito())
    if (problema !== null) {
      setErro(problema === 'futura' ? SEM_LEITURA.dataFutura : SEM_LEITURA.dataErrada)
      return
    }
    setErro(null)
    registrar.mutate({ childId, documentId: doc.id, data: iso, tipo: tipo.trim() })
  }
  const erroDoBack = registrar.isError ? textoDoErro(registrar.error) : null
  const campos = (
    <div className={css.campos}>
      <Campo
        rotulo={SEM_LEITURA.tipo}
        valor={tipo}
        aoMudar={setTipo}
        maxLength={100}
        autoComplete="off"
        // O Enter do tipo leva à data; o da data registra: com o teclado aberto, ninguém precisa procurar o botão.
        enterKeyHint="next"
        onKeyDown={(evento) => {
          if (evento.key !== 'Enter') return
          evento.preventDefault()
          campoDaData.current?.focus()
        }}
      />
      <Campo
        ref={campoDaData}
        rotulo={SEM_LEITURA.data}
        valor={data}
        aoMudar={(texto) => {
          setErro(null)
          setData(texto)
        }}
        mascara="data"
        largura={200}
        enterKeyHint="done"
        onKeyDown={(evento) => {
          if (evento.key === 'Enter') {
            evento.preventDefault()
            enviar()
          }
        }}
        ajuda={SEM_LEITURA.dataAjuda}
        erro={erro ?? undefined}
      />
    </div>
  )
  const botao = (
    <Botao
      alto={telefone}
      cheio={telefone}
      aria-disabled={!pronto || undefined}
      aria-describedby={telefone && falta ? idDoQueFalta : undefined}
      carregando={registrar.isPending}
      textoCarregando={SEM_LEITURA.registrando}
      onClick={enviar}
    >
      {SEM_LEITURA.registrar}
    </Botao>
  )
  const aviso = erroDoBack ? (
    <Aviso className={css.aviso} titulo={erroDoBack.titulo}>
      {erroDoBack.oQueFazer}
    </Aviso>
  ) : null

  if (!doc.enviadoPorVoce) {
    return (
      <Arranjo topo={topoDaLeitura(doc, true)} titulo={SEM_LEITURA.titulo} apoio={SEM_LEITURA.apoio} lado={<PapelDaLeitura doc={doc} className={css.visor} />}>
        {passos}
        <FioItem key="so-quem-enviou" estado="futuro" fim py={11}>
          <p className={css.depoisFio}>{SEM_LEITURA.soQuemEnviou}</p>
        </FioItem>
      </Arranjo>
    )
  }

  // No telefone, "Registrar tipo e data" fica na doca, como a ação de toda tarefa: à vista sem rolar, mesmo no
  // telefone baixo. Com o teclado aberto, o Enter da data registra.
  if (telefone) {
    return (
      <Arranjo
        topo={topoDaLeitura(doc, true)}
        titulo={SEM_LEITURA.titulo}
        tituloSoLeitor
        papel={{ visor: <PapelDaLeitura doc={doc} className={css.visor} />, onde: 'antes' }}
        doca={
          <Doca tom="claro" ponto={pronto ? 'aceso' : 'futuro'}>
            {botao}
          </Doca>
        }
      >
        <FioItem key="o-que-houve">
          <Folha className={css.etapa}>
            <h3 className={css.etapaTitulo}>{SEM_LEITURA.titulo}</h3>
            <Selo codigo="registrado_a_mao" />
            <p className={css.texto}>{SEM_LEITURA.apoioTelefone}</p>
          </Folha>
        </FioItem>
        <FioItem key="campos" estado={pronto ? 'normal' : 'aceso'} py={10}>
          {campos}
          {falta ? (
            <p className={css.ajuda} id={idDoQueFalta}>
              {falta}.
            </p>
          ) : null}
          {aviso}
        </FioItem>
      </Arranjo>
    )
  }

  return (
    <Arranjo topo={topoDaLeitura(doc, true)} titulo={SEM_LEITURA.titulo} apoio={SEM_LEITURA.apoio} lado={<PapelDaLeitura doc={doc} className={css.visor} />}>
      {passos}
      <FioItem key="registrar" estado="aceso" fim py={37}>
        <Folha como="article" nova className={css.etapa}>
          <div className={css.etapaTopo}>
            <h3 className={css.etapaTitulo}>{SEM_LEITURA.etapa}</h3>
            <Selo codigo="registrado_a_mao" />
          </div>
          <p className={css.texto}>{SEM_LEITURA.texto}</p>
          {campos}
          {/* Rolando a coluna, o botão fica preso no pé dela, dentro da folha */}
          <div className={`${css.acoes} ${css.acoesNoPe}`}>
            {botao}
            <span className={css.meta}>{falta ?? SEM_LEITURA.naoMuda}</span>
          </div>
          {aviso}
        </Folha>
      </FioItem>
    </Arranjo>
  )
}

/** O documento sem mais o que fazer: perdeu a confirmação, ou o leitor não tem mais a cópia. */
export function Encerrado({ doc, childId, podeEnviar }: { doc: Documento; childId: string; podeEnviar: boolean }) {
  const telefone = useArranjo() === 'telefone'
  const indisponivel = doc.status === 'indisponivel_no_motor'
  return (
    <Arranjo
      topo={topoDaLeitura(doc)}
      titulo={indisponivel ? ENCERRADO.indisponivelTitulo : ENCERRADO.naoConfirmadoTitulo}
      apoio={DETALHE_DO_DOCUMENTO[doc.status]}
    >
      <FioItem key="recebido" className={css.passo} py={11} antes={20}>
        <Passo titulo={LENDO.recebido} meta={quando(doc.enviadoEm)} />
      </FioItem>
      <FioItem key="fim" estado={indisponivel && podeEnviar ? 'aceso' : 'futuro'} fim py={22} antes={18} className={css.confirmar}>
        {indisponivel && podeEnviar ? (
          <LinkBotao to={`/c/${childId}/enviar`} cheio={telefone} alto={telefone}>
            {RECUSADO.enviarOutro}
          </LinkBotao>
        ) : (
          <LinkBotao to={`/c/${childId}`} variante="contorno">
            {ACOES.voltarALinhaDoTempo}
          </LinkBotao>
        )}
      </FioItem>
    </Arranjo>
  )
}

/**
 * O laudo descartado: a frase no lugar da conferência, onde a coisa aconteceu, e o caminho de volta. O documento já
 * não existe para quem olha; a tela usa o que sabia dele antes do descarte.
 */
export function Descartado({ doc, childId, nomeDaCrianca }: { doc: Documento; childId: string; nomeDaCrianca: string }) {
  const telefone = useArranjo() === 'telefone'
  const voltar = useRef<HTMLDivElement | null>(null)
  // O foco estava no botão que sumiu: no computador, vai para o caminho de volta, depois da frase que o leitor de tela
  // já ouviu. No telefone o caminho fica na doca, à vista.
  useEffect(() => {
    if (!telefone) voltar.current?.querySelector<HTMLElement>('a')?.focus()
  }, [telefone])
  const link = (
    <LinkBotao to={`/c/${childId}`} cheio={telefone} alto={telefone}>
      {ACOES.voltarALinhaDoTempo}
    </LinkBotao>
  )
  return (
    <Arranjo
      topo={topoDaLeitura(doc)}
      titulo={DESCARTADO.titulo}
      apoio={DESCARTADO.apoio(primeiroNomeDe(nomeDaCrianca))}
      doca={
        telefone ? (
          <Doca tom="claro" ponto="aceso">
            {link}
          </Doca>
        ) : undefined
      }
    >
      <FioItem key="descartado" estado={telefone ? 'normal' : 'aceso'} fim={!telefone} pulsa={false} py={telefone ? 27 : 37}>
        <Folha como="article" nova={!telefone} className={css.etapa}>
          <div role="status" className={comum.entra}>
            <h3 className={css.etapaTitulo}>{DESCARTADO.frase}</h3>
            <p className={css.texto}>{DESCARTADO.arquivo(telefone)}</p>
          </div>
          {telefone ? null : (
            <div className={css.acoes} ref={voltar}>
              {link}
            </div>
          )}
        </Folha>
      </FioItem>
    </Arranjo>
  )
}

/** Laudo lido de outra pessoa, que ainda espera a conferência de quem enviou. */
export function AguardandoQuemEnviou({ doc }: { doc: Documento }) {
  return (
    <Arranjo
      topo={topoDaLeitura(doc)}
      titulo={SITUACAO_DO_DOCUMENTO.aguardando_conferencia}
      apoio={AGUARDANDO.apoio}
      lado={doc.podeAbrir ? <PapelDaLeitura doc={doc} className={css.visor} /> : null}
    >
      {passosFeitos(doc)}
      <FioItem key="espera" estado="futuro" fim py={11}>
        <p className={css.depoisFio}>{AGUARDANDO.fim}</p>
      </FioItem>
    </Arranjo>
  )
}
