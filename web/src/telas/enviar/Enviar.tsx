// Enviar documento (maquetes/10-enviar.html): escolher o PDF (no computador, escolher ou soltar), ver antes de enviar,
// enviando, e o envio que não deu certo. Aceito o envio, a mesma tela segue em /c/:childId/laudo/:documentId (sem tela
// no meio): a leitura, a conferência e o fecho moram em Laudo.tsx. A fase é a da máquina do envio
// (src/dominio/envio/maquina.ts); a tela só chama o back e conta o tempo.
import { useEffect, useReducer, useRef, useState, type DragEvent } from 'react'
import { useNavigate } from 'react-router'
import { useEnviarDocumento } from '../../api/consultas.ts'
import { avancar, falhaDoEnvio, INICIO, podeTentarDeNovo, problemaDoArquivo, type Fase } from '../../dominio/envio/maquina.ts'
import { plural, primeiroNomeDe } from '../../dominio/formatar.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { useCriancaDaRota } from '../../moldura/Sessao.tsx'
import { ACOES } from '../../textos/comuns.ts'
import { Botao, Doca, FioItem, Folha } from '../../ui/index.ts'
import { Arranjo } from './Arranjo.tsx'
import css from './enviar.module.css'
import { tamanhoDoArquivo } from './formato.ts'
import { descartarPrevia, guardarComODocumento, prepararPrevia, type ArquivoNoAparelho } from './noAparelho.ts'
import { Papel } from './Papel.tsx'
import {
  DEPOIS_DO_ENVIO,
  ENVIANDO,
  ESCOLHER,
  FALHA_DO_ENVIO,
  LIMITES_DO_ENVIO,
  PREVIA,
  problemaDoArquivoEscolhido,
  textoDaFalhaDoEnvio,
} from './textos.ts'

const TOPO = { apoio: 'Novo documento' }

/** "PDF, 2 páginas, 412 KB" */
function descricaoDoArquivo(tamanho: number, paginas: number | null): string {
  return paginas === null ? `PDF, ${tamanhoDoArquivo(tamanho)}` : `PDF, ${plural(paginas, 'página', 'páginas')}, ${tamanhoDoArquivo(tamanho)}`
}

/** O seletor de arquivos abre sozinho quando a pessoa acabou de tocar em "Enviar documento" (o navegador só deixa assim). */
function acabouDeTocar(): boolean {
  const ativacao = (navigator as Navigator & { userActivation?: { isActive: boolean } }).userActivation
  return ativacao?.isActive === true
}

export default function Enviar() {
  const { childId, crianca } = useCriancaDaRota()
  const navegar = useNavigate()
  const telefone = useArranjo() === 'telefone'
  const [fase, despachar] = useReducer(avancar, INICIO as Fase)
  const [arquivo, setArquivo] = useState<File | null>(null)
  const [previa, setPrevia] = useState<ArquivoNoAparelho | null>(null)
  const [recusado, setRecusado] = useState<{ nome: string; tamanho: number } | null>(null)
  const [pagina, setPagina] = useState(1)
  const [soltando, setSoltando] = useState(false)
  const entrada = useRef<HTMLInputElement | null>(null)
  const versao = useRef(0)
  const entregue = useRef<ArquivoNoAparelho | null>(null)
  /** O documento que nasceu do envio: a prévia que terminar depois dele vai para ele, não para o lixo sem liberar. */
  const enviado = useRef<string | null>(null)
  /** A prévia de agora, para o envio que volta depois de ela terminar (a resposta do envio vem de outro desenho). */
  const previaAtual = useRef<ArquivoNoAparelho | null>(null)
  useEffect(() => {
    previaAtual.current = previa
  }, [previa])
  const abriuSozinho = useRef(false)
  const enviar = useEnviarDocumento()

  const abrirSeletor = () => entrada.current?.click()

  useEffect(() => {
    if (abriuSozinho.current) return
    abriuSozinho.current = true
    if (acabouDeTocar()) abrirSeletor()
  }, [])

  // A prévia que não foi entregue ao documento sai da memória ao trocar de arquivo ou sair da tela.
  useEffect(() => () => {
    if (previa !== null && entregue.current !== previa) descartarPrevia(previa)
  }, [previa])

  const escolher = (escolhido: File | undefined) => {
    if (!escolhido) return
    const dados = { nome: escolhido.name, tamanho: escolhido.size, tipo: escolhido.type }
    despachar({ tipo: 'arquivo_escolhido', arquivo: dados })
    versao.current += 1
    setPrevia(null)
    setPagina(1)
    if (problemaDoArquivo(dados) !== null) {
      setRecusado(dados)
      setArquivo(null)
      return
    }
    setRecusado(null)
    setArquivo(escolhido)
    const pedido = versao.current
    prepararPrevia(escolhido)
      .then((pronta) => {
        if (versao.current !== pedido) {
          descartarPrevia(pronta)
          return
        }
        if (enviado.current !== null) {
          // O envio saiu antes da prévia terminar: ela vai com o documento, para o papel da leitura.
          entregue.current = pronta
          guardarComODocumento(enviado.current, pronta)
        }
        setPrevia(pronta)
      })
      .catch(() => {
        // O aparelho não conseguiu ler o arquivo: a prévia acaba sem páginas ("a prévia não abre no aparelho"),
        // em vez de ficar em "Abrindo o PDF" para sempre. O envio continua possível.
        if (versao.current === pedido) setPrevia({ nome: escolhido.name, tamanho: escolhido.size, paginas: null, imagens: [] })
      })
  }

  const trocar = () => {
    despachar({ tipo: 'arquivo_removido' })
    setArquivo(null)
    abrirSeletor()
  }

  const mandar = () => {
    if (!arquivo || !childId) return
    despachar({ tipo: 'enviar' })
    enviar.mutate(
      { childId, arquivo },
      {
        onSuccess: ({ documentId }) => {
          const noAparelho = previaAtual.current ?? { nome: arquivo.name, tamanho: arquivo.size, paginas: null, imagens: [] }
          entregue.current = noAparelho
          enviado.current = documentId
          guardarComODocumento(documentId, noAparelho)
          despachar({ tipo: 'envio_aceito', documentId, agora: Date.now() })
          navegar(`/c/${childId}/laudo/${documentId}`, { replace: true })
        },
        onError: (erro) => despachar({ tipo: 'envio_falhou', falha: falhaDoEnvio(erro.tipo, erro.codigo) }),
      },
    )
  }

  const aoSoltar = (evento: DragEvent<HTMLElement>) => {
    evento.preventDefault()
    setSoltando(false)
    escolher(evento.dataTransfer.files[0])
  }

  const seletor = (
    <input
      ref={entrada}
      type="file"
      accept="application/pdf,.pdf"
      hidden
      onChange={(evento) => {
        escolher(evento.target.files?.[0])
        // Deixa escolher o mesmo arquivo de novo depois de uma recusa.
        evento.target.value = ''
      }}
    />
  )

  const primeiroNome = crianca ? primeiroNomeDe(crianca.nome) : ''
  const papel = (classe: string | undefined) => (
    <Papel
      className={classe}
      documentId={null}
      local={previa}
      abrindoLocal={previa === null}
      pagina={pagina}
      totalDePaginas={previa?.paginas ?? 1}
      aoTrocarPagina={setPagina}
      podeBuscar={false}
      podeVer
      descricao="do PDF escolhido, ainda não enviado"
    />
  )

  if (fase.fase === 'escolher') {
    const problema = fase.problema && recusado ? problemaDoArquivoEscolhido(fase.problema, recusado.nome, tamanhoDoArquivo(recusado.tamanho)) : null
    if (telefone) {
      return (
        <>
          {seletor}
          <Arranjo
            topo={TOPO}
            titulo={problema ? ESCOLHER.titulo : ESCOLHER.tituloTelefone}
            apoio={problema ? ESCOLHER.antes : ESCOLHER.telefone}
            depois={problema ? null : <p className={css.depoisTelefone}>{ESCOLHER.depoisTelefone}</p>}
            doca={
              <Doca tom="claro" ponto="aceso">
                <Botao cheio alto onClick={abrirSeletor}>
                  {problema ? ESCOLHER.outro : ESCOLHER.botao}
                </Botao>
              </Doca>
            }
          >
            {problema ? (
              <FioItem key="problema">
                <Folha className={css.etapa}>
                  <h3 className={css.etapaTitulo}>{problema.titulo}</h3>
                  <p className={css.texto}>{problema.texto}</p>
                  <p className={css.texto}>{problema.oQueFazer}</p>
                  <p className={css.meta}>{LIMITES_DO_ENVIO}</p>
                </Folha>
              </FioItem>
            ) : (
              <FioItem key="o-que-entra">
                <Folha className={css.etapa}>
                  <h3 className={css.etapaTitulo}>{ESCOLHER.oQueEntra}</h3>
                  <p className={css.texto}>{LIMITES_DO_ENVIO}</p>
                  <p className={css.meta}>{ESCOLHER.foto}</p>
                  <p className={css.meta}>{ESCOLHER.whatsapp}</p>
                </Folha>
              </FioItem>
            )}
          </Arranjo>
        </>
      )
    }
    return (
      <>
        {seletor}
        <Arranjo
          topo={TOPO}
          titulo={ESCOLHER.titulo}
          apoio={problema ? ESCOLHER.antes : ESCOLHER.nenhum}
          lado={
            <button
              type="button"
              className={[css.soltar, soltando ? css.soltando : null].filter(Boolean).join(' ')}
              onClick={abrirSeletor}
              onDragOver={(evento) => {
                evento.preventDefault()
                setSoltando(true)
              }}
              onDragLeave={() => setSoltando(false)}
              onDrop={aoSoltar}
            >
              <span className={css.soltarTitulo}>{ESCOLHER.soltar}</span>
              <span className={css.soltarApoio}>{ESCOLHER.soltarApoio}</span>
            </button>
          }
        >
          {problema ? (
            <FioItem key="problema" estado="aceso" fim py={37}>
              <Folha como="article" nova className={css.etapa}>
                <h3 className={css.etapaTitulo}>{problema.titulo}</h3>
                <p className={css.texto}>{problema.texto}</p>
                <p className={css.texto}>{problema.oQueFazer}</p>
                <div className={css.acoes}>
                  <Botao onClick={abrirSeletor}>{ESCOLHER.outro}</Botao>
                  <span className={css.meta}>{ESCOLHER.soltarAoLadoCurto}</span>
                </div>
                <p className={css.limites}>{LIMITES_DO_ENVIO}</p>
              </Folha>
            </FioItem>
          ) : (
            [
              <FioItem key="escolher" estado="aceso" py={44} className={css.comBotao}>
                <Folha como="article" nova className={css.etapa}>
                  <div className={css.acoes}>
                    <Botao onClick={abrirSeletor}>{ESCOLHER.botao}</Botao>
                    <span className={css.meta}>{ESCOLHER.soltarAoLado}</span>
                  </div>
                  <p className={css.limites}>{LIMITES_DO_ENVIO}</p>
                </Folha>
              </FioItem>,
              <FioItem key="depois" estado="futuro" fim py={11}>
                <p className={css.depoisFio}>{DEPOIS_DO_ENVIO}</p>
              </FioItem>,
            ]
          )}
        </Arranjo>
      </>
    )
  }

  // Do "pronto" em diante o arquivo existe; depois do aceito a tela já foi para o laudo.
  const nome = arquivo?.name ?? ''
  const tamanho = arquivo?.size ?? 0
  const descricao = descricaoDoArquivo(tamanho, previa?.paginas ?? null)
  const arquivoNoFio = telefone ? (
    <FioItem key="arquivo" py={11} className={css.arquivoNoFio}>
      <div>
        <strong>{nome}</strong>
        <span className={css.meta}>{descricao}</span>
      </div>
      {fase.fase === 'pronto' ? (
        <Botao variante="neutro" compacto onClick={trocar} aria-label={PREVIA.trocar}>
          {PREVIA.trocarCurto}
        </Botao>
      ) : null}
    </FioItem>
  ) : (
    <FioItem key="arquivo" className={css.passo} py={11} antes={20}>
      <strong>{nome}</strong>
      <span className={css.meta}>{descricao}</span>
    </FioItem>
  )

  if (fase.fase === 'pronto') {
    if (telefone) {
      return (
        <>
          {seletor}
          <Arranjo
            topo={TOPO}
            titulo={PREVIA.titulo}
            apoio={PREVIA.apoio(primeiroNome)}
            papel={{ visor: papel(css.visor), onde: 'depois', altura: 'alta' }}
            doca={
              <Doca tom="claro" ponto="aceso">
                <Botao cheio alto onClick={mandar}>
                  {PREVIA.enviar}
                </Botao>
              </Doca>
            }
          >
            {arquivoNoFio}
          </Arranjo>
        </>
      )
    }
    return (
      <>
        {seletor}
        <Arranjo topo={TOPO} titulo={PREVIA.titulo} apoio={PREVIA.apoio(primeiroNome)} lado={papel(css.visor)}>
          <FioItem key="arquivo" estado="aceso" py={35}>
            <Folha como="article" nova className={css.etapa}>
              <p className={css.arquivo}>{nome}</p>
              <p className={css.meta}>{descricao}</p>
              <div className={css.acoes}>
                <Botao onClick={mandar}>{PREVIA.enviar}</Botao>
                <Botao variante="neutro" onClick={trocar}>
                  {PREVIA.trocar}
                </Botao>
              </div>
            </Folha>
          </FioItem>
          <FioItem key="depois" estado="futuro" fim py={11}>
            <p className={css.depoisFio}>{DEPOIS_DO_ENVIO}</p>
          </FioItem>
        </Arranjo>
      </>
    )
  }

  if (fase.fase === 'envio_falhou') {
    const rede = fase.falha === 'rede'
    const texto = textoDaFalhaDoEnvio(fase.falha)
    const tentar = podeTentarDeNovo(fase.falha)
    const acaoPrincipal = tentar ? (
      <Botao cheio={telefone} alto={telefone} onClick={mandar}>
        {ACOES.tentarDeNovo}
      </Botao>
    ) : (
      <Botao cheio={telefone} alto={telefone} onClick={trocar}>
        {ESCOLHER.outro}
      </Botao>
    )
    const etapa = (
      <Folha como="article" nova={!telefone} className={css.etapa}>
        <h3 className={css.etapaTitulo}>{texto.titulo}</h3>
        <p className={css.texto}>{texto.oQueFazer}</p>
        <p className={css.meta}>{rede ? FALHA_DO_ENVIO.jaChegou : FALHA_DO_ENVIO.ficaEscolhido}</p>
        {telefone ? null : (
          <div className={css.acoes}>
            {acaoPrincipal}
            {tentar ? (
              <Botao variante="neutro" onClick={trocar}>
                {PREVIA.trocar}
              </Botao>
            ) : null}
          </div>
        )}
      </Folha>
    )
    return (
      <>
        {seletor}
        <Arranjo
          topo={TOPO}
          titulo={rede ? FALHA_DO_ENVIO.tituloRede : FALHA_DO_ENVIO.titulo}
          apoio={rede ? FALHA_DO_ENVIO.apoioRede : FALHA_DO_ENVIO.apoio}
          lado={papel(css.visor)}
          doca={
            telefone ? (
              <Doca tom="claro" ponto="aceso">
                {acaoPrincipal}
              </Doca>
            ) : undefined
          }
        >
          {arquivoNoFio}
          <FioItem key="falha" estado={telefone ? 'normal' : 'aceso'} fim={!telefone} py={telefone ? 27 : 37}>
            {etapa}
          </FioItem>
        </Arranjo>
      </>
    )
  }

  // enviando (e o instante entre o aceito e a troca de rota)
  return (
    <>
      {seletor}
      <Arranjo topo={TOPO} titulo={ENVIANDO.titulo} apoio={ENVIANDO.apoio} lado={papel(css.visor)}>
        {arquivoNoFio}
        <FioItem key="enviando" estado="aceso" py={telefone ? 27 : 37}>
          <Folha como="article" nova className={css.etapa} role="status">
            <h3 className={css.etapaTitulo}>{ENVIANDO.etapa}</h3>
            <p className={css.texto}>{ENVIANDO.subindo(tamanhoDoArquivo(tamanho))}</p>
            <p className={css.meta}>{ENVIANDO.sair}</p>
          </Folha>
        </FioItem>
        <FioItem key="depois" estado="futuro" fim py={11}>
          <p className={css.depoisFio}>{ENVIANDO.depois}</p>
        </FioItem>
      </Arranjo>
    </>
  )
}
