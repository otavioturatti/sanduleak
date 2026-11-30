// As peças da conferência (maquetes/20-conferir.html): o valor da vez com o campo, o valor que espera a vez, a linha do
// valor decidido, as páginas recolhidas e a lista dos valores lidos sem dúvida, com "Mudar" à vista.
// Peças locais deste fluxo, candidatas ao sistema (src/ui) quando outro fluxo precisar.
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import type { Decisao } from '../../../contrato/codigos.ts'
import type { ErroDaApi } from '../../api/erros.ts'
import type { ItemDaConferencia, PaginaDaConferencia } from '../../api/modelos.ts'
import comum from '../../estilo/comum.module.css'
import { textoDoErro } from '../../textos/erros.ts'
import { Aviso, Botao, Campo, Folha, ItemDeConferencia } from '../../ui/index.ts'
import css from './enviar.module.css'
import {
  avaliarDigitado,
  digitadoNaTela,
  formaDaDecisao,
  formatarNumero,
  guardadoNaTela,
  lidoNaTela,
  nomeCurto,
  nomeNaFrase,
  notaDoDigitado,
  podeDigitar,
  referenciaNaTela,
  resumoDaDecisao,
  valorParaOCampo,
  type AvaliacaoDoDigitado,
  type FormaDaDecisao,
  type NotaDoDigitado,
} from './regra.ts'
import { CONFERIR, motivoDoItem } from './textos.ts'

/** A nova busca do laudo falhou com a tela aberta: a tela continua e diz, com "Buscar de novo". */
export interface BuscaQueFalhou {
  erro: ErroDaApi
  tentando: boolean
  tentarDeNovo: () => void
}

export interface PropsDoValorDaVez {
  item: ItemDaConferencia
  /** "1 de 2"; na página inteira, o número em negrito. */
  posicao: number
  total: number
  paginaInteira: boolean
  rascunho: string
  aoMudarRascunho: (texto: string) => void
  falha: ErroDaApi | null
  guardando: boolean
  aoDecidir: (decisao: Decisao, valorCorrigido?: number) => void
  /** Mudando uma decisão já guardada: "Cancelar" volta à linha recolhida. */
  aoCancelar?: () => void
  telefone: boolean
  /** O rodapé da tela cheia do telefone: só o nome, o lido, o campo e "Guardar". */
  curto?: boolean
  /**
   * Telefone com o teclado aberto: sobra pouco, e o item mostra só o lido numa linha, o campo e "Guardar". A árvore é
   * a mesma do item inteiro, para o campo não perder o foco quando o teclado abre.
   */
  teclado?: boolean
  /** Borda Petróleo e foco: é o valor da vez. */
  daVez?: boolean
  /** Marca o campo (ou o botão) que recebe o foco quando o valor vira o da vez. */
  focoDaVez?: boolean
  /** "Não é exame" entre as decisões (a médica que muda um valor depois da família só corrige o número). */
  permiteNaoEExame?: boolean
}

/** No telefone o motivo fica na primeira frase ("O leitor não tem certeza deste número."): o resto diz o que o papel já mostra. */
function primeiraFrase(texto: string, telefone: boolean): string {
  if (!telefone) return texto
  const fim = texto.indexOf('. ')
  return fim === -1 ? texto : texto.slice(0, fim + 1)
}

/** A nota embaixo do campo: as duas leituras do ponto (sem propor nenhuma), ou o que será guardado com a conta. */
function TextoDaNota({ nota, item }: { nota: NotaDoDigitado; item: ItemDaConferencia }) {
  if (nota.tipo === 'ponto') return <>{CONFERIR.pontoNota(nota.decimal, nota.milhar)}</>
  return (
    <>
      {CONFERIR.sera} <strong>{nota.guardado}</strong>
      {CONFERIR.seraFim(nomeNaFrase(item.nome))}
    </>
  )
}

/** O rótulo do campo. "Valor que está no laudo" só quando o campo está na unidade do papel. */
function rotuloDoCampo(item: ItemDaConferencia, forma: FormaDaDecisao) {
  const naUnidadeDoPapel = forma.tipo === 'campo' && forma.naUnidadeDoPapel
  if (!naUnidadeDoPapel && item.unidadeDoCampo) {
    return (
      <>
        {CONFERIR.rotuloEm(item.unidadeDoCampo)}
        <span className={comum.soLeitor}>, de {item.nome}</span>
      </>
    )
  }
  return (
    <>
      Valor que está no laudo<span className={comum.soLeitor}>, de {item.nome}</span>
      {item.unidadeDoCampo ? `, em ${item.unidadeDoCampo}` : ''}
    </>
  )
}

type Pergunta = Extract<AvaliacaoDoDigitado, { tipo: 'perguntar' }>

/**
 * A pergunta antes de guardar: "É 51 mesmo?" (o mesmo número que o leitor achou fora do plausível) ou "O ponto separa
 * decimais ou milhares?" (o ponto com três casas), com as duas leituras como botões de mesmo peso: a tela não propõe
 * nenhuma. Ao abrir, o foco vai para "Escrever de novo", a resposta segura: o Enter nunca escolhe sozinho.
 */
function PerguntaAntesDeGuardar({
  pergunta,
  item,
  aoConfirmar,
  aoEscreverDeNovo,
  pedidoDeFoco,
}: {
  pergunta: Pergunta
  item: ItemDaConferencia
  aoConfirmar: (digitado: number) => void
  aoEscreverDeNovo: () => void
  /** Muda a cada Enter no campo com a pergunta aberta: o foco volta para a resposta segura. */
  pedidoDeFoco: number
}) {
  const caixa = useRef<HTMLDivElement | null>(null)
  useLayoutEffect(() => {
    caixa.current?.querySelector<HTMLElement>('[data-resposta-segura]')?.focus()
  }, [pedidoDeFoco])
  const escreverDeNovo = (
    <Botao variante="neutro" data-resposta-segura="" onClick={aoEscreverDeNovo}>
      {CONFERIR.escreverDeNovo}
    </Botao>
  )
  if (pergunta.motivo === 'ponto') {
    const { decimal, milhar } = pergunta
    return (
      <div ref={caixa}>
        <Aviso
          tom="pergunta"
          className={css.aviso}
          titulo={CONFERIR.pontoPergunta}
          acoes={
            <>
              <Botao variante="contorno" onClick={() => aoConfirmar(decimal.digitado)}>
                {CONFERIR.guardarLeitura(digitadoNaTela(item, decimal.digitado, true))}
              </Botao>
              <Botao variante="contorno" onClick={() => aoConfirmar(milhar.digitado)}>
                {CONFERIR.guardarLeitura(digitadoNaTela(item, milhar.digitado, true))}
              </Botao>
              {escreverDeNovo}
            </>
          }
        >
          {CONFERIR.pontoTexto}
        </Aviso>
      </div>
    )
  }
  return (
    <div ref={caixa}>
      <Aviso
        tom="pergunta"
        className={css.aviso}
        titulo={CONFERIR.pergunta(formatarNumero(pergunta.leitura.digitado))}
        acoes={
          <>
            <Botao onClick={() => aoConfirmar(pergunta.leitura.digitado)}>{CONFERIR.sim(digitadoNaTela(item, pergunta.leitura.digitado))}</Botao>
            {escreverDeNovo}
          </>
        }
      >
        {CONFERIR.perguntaTexto}
      </Aviso>
    </div>
  )
}

/** O valor da vez: o que o leitor leu, a referência impressa, o motivo, o campo e a decisão. */
export function ValorDaVez({
  item,
  posicao,
  total,
  paginaInteira,
  rascunho,
  aoMudarRascunho,
  falha,
  guardando,
  aoDecidir,
  aoCancelar,
  telefone,
  curto = false,
  teclado = false,
  daVez = true,
  focoDaVez = false,
  permiteNaoEExame = true,
}: PropsDoValorDaVez) {
  const [perguntando, setPerguntando] = useState(false)
  const [pedidoDeFoco, setPedidoDeFoco] = useState(0)
  const [mostrarInvalido, setMostrarInvalido] = useState(false)
  const campo = useRef<HTMLInputElement | null>(null)
  const idDaAjuda = useId()
  const lido = lidoNaTela(item)
  const referencia = referenciaNaTela(item.impresso.referencia)
  const avaliacao = avaliarDigitado(item, rascunho)
  const contagem = paginaInteira ? (
    <>
      <strong>{posicao}</strong> de {total}
    </>
  ) : (
    `${posicao} de ${total}`
  )

  const forma = formaDaDecisao(item)

  // Sem campo de número: o nome que o leitor não reconheceu, o exame cuja unidade em Exames não é conhecida, ou o papel
  // em outra unidade sem a conversão. A tela diz por quê e oferece o que o back aceita: guardar sem gráfico (vai como
  // "não é exame") e, quando a tela sabe o número convertido pelo leitor, "Certo".
  if (forma.tipo !== 'campo') {
    const convertido = forma.tipo === 'sem_conversao' ? forma.convertido : null
    const principal = daVez ? 'principal' : 'contorno'
    const botaoCerto =
      convertido === null ? null : (
        <Botao
          cheio={telefone}
          alto={telefone}
          variante={principal}
          carregando={guardando}
          textoCarregando={CONFERIR.guardando}
          onClick={() => aoDecidir('certo')}
          data-foco-da-vez={focoDaVez ? '' : undefined}
          className={telefone ? css.botaoDoItem : undefined}
        >
          {CONFERIR.certo}
        </Botao>
      )
    const botao = (
      <Botao
        cheio={telefone}
        alto={telefone}
        variante={convertido === null ? principal : 'neutro'}
        carregando={guardando && convertido === null}
        textoCarregando={CONFERIR.guardando}
        onClick={() => aoDecidir('nao_e_exame')}
        data-foco-da-vez={focoDaVez && convertido === null ? '' : undefined}
        className={telefone ? css.botaoDoItem : undefined}
      >
        {CONFERIR.semGrafico}
      </Botao>
    )
    const porque =
      forma.tipo === 'sem_conversao'
        ? [
            CONFERIR.semConversao(forma.noLaudo, forma.emExames),
            convertido === null ? null : CONFERIR.convertido(guardadoNaTela(item, convertido)),
            CONFERIR.semGraficoExplica,
          ]
            .filter(Boolean)
            .join(' ')
        : item.nomeReconhecido
          ? CONFERIR.semUnidade
          : motivoDoItem(item.motivos, false, true)
    return (
      <ItemDeConferencia
        daVez={daVez}
        titulo={item.nome}
        className={comum.entra}
        contagem={
          telefone ? (
            contagem
          ) : (
            <>
              {contagem}
              {lido ? (
                <>
                  , o leitor leu <strong>{lido}</strong>
                </>
              ) : null}
            </>
          )
        }
      >
        {telefone && lido ? (
          <p className={css.refLinha}>
            {CONFERIR.leu} <strong>{lido}</strong>
          </p>
        ) : null}
        <p className={css.motivoNoCorpo}>{porque}</p>
        {falha ? <FalhaAoGuardar falha={falha} rascunho={null} /> : null}
        <div className={telefone ? undefined : css.acoes}>
          {botaoCerto}
          {botao}
          {aoCancelar ? (
            <Botao variante="neutro" onClick={aoCancelar}>
              {CONFERIR.cancelar}
            </Botao>
          ) : null}
        </div>
      </ItemDeConferencia>
    )
  }

  const guardar = () => {
    if (avaliacao.tipo === 'vazio') {
      campo.current?.focus()
      return
    }
    if (avaliacao.tipo === 'invalido') {
      setMostrarInvalido(true)
      return
    }
    if (avaliacao.tipo === 'perguntar') {
      setPerguntando(true)
      return
    }
    if (avaliacao.tipo === 'guardar') aoDecidir('corrigido', avaliacao.valorCorrigido)
  }
  const confirmar = (digitado: number) => {
    const outraVez = avaliarDigitado(item, rascunho, { confirmado: digitado })
    setPerguntando(false)
    if (outraVez.tipo === 'guardar') aoDecidir('corrigido', outraVez.valorCorrigido)
  }
  const escreverDeNovo = () => {
    setPerguntando(false)
    aoMudarRascunho('')
    campo.current?.focus()
  }

  const nota = notaDoDigitado(item, rascunho)
  const vazio = avaliacao.tipo === 'vazio'
  const rotulo = rotuloDoCampo(item, forma)
  const botaoGuardar = perguntando ? null : (
    <Botao alto={telefone} aria-disabled={vazio || undefined} carregando={guardando} textoCarregando={CONFERIR.guardando} onClick={guardar}>
      {falha ? CONFERIR.tentarDeNovo : CONFERIR.guardar}
    </Botao>
  )
  const naoEExame = permiteNaoEExame ? (
    <Botao variante="neutro" onClick={() => aoDecidir('nao_e_exame')} className={telefone ? undefined : css.aDireita}>
      {CONFERIR.naoEExame}
    </Botao>
  ) : null
  const cancelar = aoCancelar ? (
    <Botao variante="neutro" aria-disabled={guardando || undefined} onClick={guardando ? undefined : aoCancelar}>
      {CONFERIR.cancelar}
    </Botao>
  ) : null
  const mostraAjuda = !perguntando && !falha && nota === null
  const ajudaNoTelefone = telefone && !curto && !teclado

  const campoDoValor = (
    <Campo
      ref={campo}
      className={css.campoDaVez}
      rotulo={rotulo}
      valor={rascunho}
      aoMudar={(texto) => {
        setPerguntando(false)
        setMostrarInvalido(false)
        aoMudarRascunho(texto)
      }}
      mascara="numero"
      unidade={item.unidadeDoCampo ?? undefined}
      largura={telefone ? undefined : 200}
      enterKeyHint="done"
      data-foco-da-vez={focoDaVez ? '' : undefined}
      onKeyDown={(evento) => {
        if (evento.key !== 'Enter') return
        evento.preventDefault()
        // Com a pergunta aberta, o Enter do campo não confirma: o foco volta para a resposta segura.
        if (perguntando) setPedidoDeFoco((n) => n + 1)
        else guardar()
      }}
      aria-describedby={ajudaNoTelefone && mostraAjuda ? idDaAjuda : undefined}
      aoLado={
        telefone ? (
          botaoGuardar
        ) : (
          <>
            {botaoGuardar}
            {naoEExame}
          </>
        )
      }
      ajuda={!telefone && !curto && mostraAjuda ? CONFERIR.ajuda : undefined}
      nota={nota ? <TextoDaNota nota={nota} item={item} /> : undefined}
      erro={mostrarInvalido ? CONFERIR.naoNumero : undefined}
    />
  )

  const pergunta =
    perguntando && avaliacao.tipo === 'perguntar' ? (
      <PerguntaAntesDeGuardar pergunta={avaliacao} item={item} aoConfirmar={confirmar} aoEscreverDeNovo={escreverDeNovo} pedidoDeFoco={pedidoDeFoco} />
    ) : null

  if (curto) {
    return (
      <div className={css.curto}>
        <header className={css.curtoTopo}>
          <h3 className={css.curtoTitulo}>{item.nome}</h3>
          <span className={css.contagem}>{contagem}</span>
        </header>
        {lido ? (
          <p className={css.leuCurto}>
            {CONFERIR.leu} <strong>{lido}</strong>
          </p>
        ) : null}
        {campoDoValor}
        {pergunta}
      </div>
    )
  }

  return (
    <ItemDeConferencia
      daVez={daVez}
      titulo={item.nome}
      contagem={contagem}
      lido={paginaInteira || teclado ? undefined : (lido ?? undefined)}
      referencia={paginaInteira || teclado ? undefined : (referencia ?? undefined)}
      rotuloDaReferencia={telefone ? CONFERIR.referenciaCurta : CONFERIR.referencia}
      motivo={paginaInteira || teclado ? undefined : primeiraFrase(motivoDoItem(item.motivos, false), telefone)}
      className={[comum.entra, paginaInteira ? css.inteira : null].filter(Boolean).join(' ')}
    >
      {teclado && lido ? (
        <p className={css.leuCurto}>
          {CONFERIR.leu} <strong>{lido}</strong>
        </p>
      ) : null}
      {paginaInteira && !teclado ? (
        <>
          {telefone ? (
            <p className={css.lidoEmTexto}>
              {CONFERIR.leu} <strong>{lido}</strong>.
            </p>
          ) : (
            <p className={css.lidoEmTexto}>
              {CONFERIR.leu} <strong>{lido}</strong>.{referencia ? ` ${CONFERIR.referencia}: ${referencia}.` : ''}
            </p>
          )}
          <p className={css.motivoNoCorpo}>{motivoDoItem(item.motivos, true)}</p>
        </>
      ) : null}
      {campoDoValor}
      {!telefone && cancelar ? <div className={css.acoesAbaixo}>{cancelar}</div> : null}
      {telefone && !teclado ? (
        <div className={css.linhaDeAcoes}>
          {naoEExame}
          {cancelar}
          {mostraAjuda ? (
            <p className={css.ajuda} id={idDaAjuda}>
              {CONFERIR.ajudaTelefone}
            </p>
          ) : null}
        </div>
      ) : null}
      {pergunta}
      {falha ? <FalhaAoGuardar falha={falha} rascunho={rascunho} /> : null}
    </ItemDeConferencia>
  )
}

/** O que houve ao guardar, logo abaixo do campo, com o que foi digitado ainda nele. */
function FalhaAoGuardar({ falha, rascunho }: { falha: ErroDaApi; rascunho: string | null }) {
  if (falha.tipo === 'rede' || falha.tipo === 'servidor' || falha.tipo === 'leitor') {
    return (
      <Aviso tom="falha" className={css.aviso} titulo={CONFERIR.falhaTitulo}>
        {rascunho ? CONFERIR.falhaRede(rascunho) : CONFERIR.falhaSemValor}
      </Aviso>
    )
  }
  const texto = textoDoErro(falha)
  return (
    <Aviso tom="falha" className={css.aviso} titulo={texto.titulo}>
      {texto.oQueFazer}
    </Aviso>
  )
}

/** A nova busca falhou: o aviso no alto do fio, e a conferência continua embaixo dele. */
export function AvisoDaBusca({ busca }: { busca: BuscaQueFalhou }) {
  return (
    <Aviso
      tom="falha"
      titulo={CONFERIR.buscaTitulo}
      acoes={
        <Botao variante="neutro" compacto carregando={busca.tentando} textoCarregando={CONFERIR.buscando} onClick={busca.tentarDeNovo}>
          {CONFERIR.buscarDeNovo}
        </Botao>
      }
    >
      {CONFERIR.buscaTexto}
    </Aviso>
  )
}

/** O valor que espera a vez, numa linha: o nome, a posição e "Abrir". */
export function ValorNaFila({
  item,
  posicao,
  total,
  telefone,
  aoAbrir,
}: {
  item: ItemDaConferencia
  posicao: number
  total: number
  telefone: boolean
  /** Sem isso (o nome do laudo ainda não foi confirmado), a linha não abre. */
  aoAbrir?: () => void
}) {
  const motivo = item.nomeReconhecido ? null : CONFERIR.nomeNaoReconhecido.toLowerCase()
  const abrir = aoAbrir ? (
    <Botao variante="neutro" compacto onClick={aoAbrir} aria-label={`${CONFERIR.abrir} ${item.nome}`}>
      {CONFERIR.abrir}
    </Botao>
  ) : null
  if (telefone) {
    return (
      <Folha className={[css.linha, css.item2, abrir ? null : css.soTexto].filter(Boolean).join(' ')}>
        <p>
          <strong>{item.nome}</strong>
          {motivo ? CONFERIR.nomeNaoReconhecido : `${posicao} de ${total}`}
        </p>
        {abrir}
      </Folha>
    )
  }
  return (
    <Folha className={[css.fechado, abrir ? null : css.soTexto].filter(Boolean).join(' ')}>
      <p>{item.nome}</p>
      <span className={css.contagem}>
        {posicao} de {total}
        {motivo ? `, ${motivo}` : ''}
      </span>
      {abrir}
    </Folha>
  )
}

/** Por que o item só pode ser guardado sem gráfico, na linha da fila. */
function motivoDoSemGrafico(item: ItemDaConferencia): string {
  const forma = formaDaDecisao(item)
  if (forma.tipo === 'sem_conversao') return CONFERIR.semConversaoCurto(forma.noLaudo, forma.emExames)
  return item.nomeReconhecido ? CONFERIR.semUnidadeCurto : motivoDoItem(item.motivos, false, false)
}

/** O valor de uma decisão só que ainda espera a vez, aberto como na cena: o motivo e "Guardar sem gráfico" ao lado. */
export function SemGraficoNaFila({
  item,
  posicao,
  total,
  guardando,
  aoGuardar,
}: {
  item: ItemDaConferencia
  posicao: number
  total: number
  guardando: boolean
  aoGuardar: () => void
}) {
  const lido = lidoNaTela(item)
  return (
    <ItemDeConferencia
      titulo={item.nome}
      contagem={
        <>
          {posicao} de {total}
          {lido ? (
            <>
              , o leitor leu <strong>{lido}</strong>
            </>
          ) : null}
        </>
      }
    >
      <div className={css.decideLado}>
        <p>{motivoDoSemGrafico(item)}</p>
        <Botao variante="contorno" carregando={guardando} textoCarregando={CONFERIR.guardando} onClick={aoGuardar}>
          {CONFERIR.semGrafico}
        </Botao>
      </div>
    </ItemDeConferencia>
  )
}

/** A linha do valor decidido: o que ficou, o que o leitor tinha lido e "Mudar". */
export function LinhaDecidida({
  item,
  telefone,
  aoMudar,
  detalhe,
}: {
  item: ItemDaConferencia
  telefone: boolean
  aoMudar?: () => void
  /** Outro texto embaixo ("A família corrigiu: o leitor tinha lido 51 %."). */
  detalhe?: string | null
}) {
  const resumo = resumoDaDecisao(item)
  const mudar = aoMudar && resumo.podeMudar
  const embaixo = detalhe === undefined ? resumo.detalhe : detalhe
  return (
    <Folha className={[css.linha, comum.entra, mudar ? null : css.soTexto, detalhe ? css.duasLinhas : null].filter(Boolean).join(' ')}>
      <p>
        <strong>{telefone ? resumo.titulo.replace(/\.$/, '') : resumo.titulo}</strong>
        {embaixo ? <span className={css.meta}>{telefone ? embaixo.replace(/\.$/, '') : embaixo}</span> : null}
      </p>
      {mudar ? (
        <Botao variante="neutro" compacto onClick={aoMudar} aria-label={`${CONFERIR.mudar} o valor de ${item.nome}`}>
          {CONFERIR.mudar}
        </Botao>
      ) : null}
    </Folha>
  )
}

/** Várias decisões numa linha só, com "Ver" para abrir cada uma. */
export function GrupoDeDecididos({
  titulo,
  resumo,
  aberto,
  aoAlternar,
}: {
  titulo: string
  resumo: string
  aberto: boolean
  aoAlternar: () => void
}) {
  return (
    <Folha className={css.linha}>
      <p>
        <strong>{titulo}</strong>
        <span className={css.meta}>{resumo}</span>
      </p>
      <Botao variante="neutro" compacto onClick={aoAlternar} aria-expanded={aberto} aria-label={`${aberto ? CONFERIR.fechar : CONFERIR.ver} ${titulo.replace(/\.$/, '').toLowerCase()}`}>
        {aberto ? CONFERIR.fechar : CONFERIR.ver}
      </Botao>
    </Folha>
  )
}

/** As páginas com valores lidos sem dúvida, recolhidas: uma linha por página, com "Ver". */
export function PaginasRecolhidas({
  paginas,
  variasPaginas,
  telefone,
  aoVer,
  falhaDe,
}: {
  paginas: readonly PaginaDaConferencia[]
  variasPaginas: boolean
  telefone: boolean
  aoVer: (numero: number) => void
  /** A falha de cada valor: o que não foi guardado aparece na linha da página, mesmo com ela fechada. */
  falhaDe?: (id: string) => ErroDaApi | null
}) {
  if (paginas.length === 0) return null
  const linhas = paginas.map((p) => {
    const n = p.semDuvida.length
    const naoGuardados = falhaDe ? p.semDuvida.filter((i) => falhaDe(i.id) !== null).map((i) => nomeCurto(i.nome)) : []
    const aviso = naoGuardados.length > 0 ? CONFERIR.naoGuardadosNaPagina(naoGuardados) : null
    const ver = (
      <Botao variante="neutro" compacto onClick={() => aoVer(p.numero)} aria-label={`${CONFERIR.ver} os ${n} valores lidos sem dúvida${variasPaginas ? ` da página ${p.numero}` : ''}`}>
        {CONFERIR.ver}
      </Botao>
    )
    if (telefone) {
      return (
        <div key={p.numero} className={css.recT}>
          <p>
            <strong>{variasPaginas ? `Página ${p.numero}` : CONFERIR.aceitosTelefone(n)}</strong>
            {aviso ?? (variasPaginas ? CONFERIR.aceitosTelefone(n) : CONFERIR.entramComoLeu)}
          </p>
          {ver}
        </div>
      )
    }
    return (
      <div key={p.numero} className={css.rec}>
        <p>
          <strong>{CONFERIR.aceitos(variasPaginas ? p.numero : null, n)}</strong>
          {aviso ? <span className={css.meta}>{aviso}</span> : variasPaginas ? null : <span className={css.meta}>{CONFERIR.entramComoLeu}</span>}
        </p>
        {ver}
      </div>
    )
  })
  if (telefone) return <>{linhas}</>
  return <Folha className={css.recolhidos}>{linhas}</Folha>
}

export interface PropsDosValoresLidos {
  pagina: PaginaDaConferencia
  variasPaginas: boolean
  telefone: boolean
  aoFechar: () => void
  /**
   * Guarda o valor mudado e resolve verdadeiro quando o back aceitou: só então o editor fecha. Sem isso, a lista só
   * mostra (quem olha não pode mudar).
   */
  aoMudar?: (item: ItemDaConferencia, valorCorrigido: number) => Promise<boolean>
  /** A pessoa cancelou a mudança: a falha que houve sai junto. */
  aoDesistir?: (item: ItemDaConferencia) => void
  /**
   * O editor de um valor abriu (verdadeiro) ou fechou (falso), também quando a lista fecha com ele aberto: quem está
   * em cima não liga "Confirmar laudo" com um número digitado e ainda não guardado.
   */
  aoEditar?: (itemId: string, aberto: boolean) => void
  guardandoId: (id: string) => boolean
  falhaDe: (id: string) => ErroDaApi | null
}

/** Os valores lidos sem dúvida de uma página, abertos: cada um é um botão, e "Mudar" abre o campo logo abaixo. */
export function ValoresLidos({ pagina, variasPaginas, telefone, aoFechar, aoMudar, aoDesistir, aoEditar, guardandoId, falhaDe }: PropsDosValoresLidos) {
  const [mudando, setMudando] = useState<string | null>(null)
  const [rascunho, setRascunho] = useState('')
  const titulo = useId()
  const voltarFoco = useRef<string | null>(null)
  const lista = useRef<HTMLDivElement | null>(null)
  const avisar = useRef(aoEditar)
  const n = pagina.semDuvida.length
  const itemMudando = pagina.semDuvida.find((i) => i.id === mudando) ?? null

  useEffect(() => {
    avisar.current = aoEditar
  })
  useEffect(() => {
    if (mudando === null) return
    const id = mudando
    avisar.current?.(id, true)
    return () => avisar.current?.(id, false)
  }, [mudando])

  useEffect(() => {
    if (mudando !== null || voltarFoco.current === null) return
    lista.current?.querySelector<HTMLElement>(`[data-valor="${voltarFoco.current}"]`)?.focus()
    voltarFoco.current = null
  }, [mudando])

  const fechar = (id: string | null) => {
    voltarFoco.current = id
    setMudando(null)
  }

  return (
    <Folha como="section" className={`${css.aberto} ${comum.entra}`} aria-labelledby={titulo}>
      <header className={css.abertoTopo}>
        <h3 id={titulo} className={css.abertoTitulo}>
          {telefone && variasPaginas ? (
            <>
              <strong>Página {pagina.numero}</strong>
              {CONFERIR.aceitosTelefone(n)}
            </>
          ) : (
            CONFERIR.aceitos(variasPaginas ? pagina.numero : null, n)
          )}
        </h3>
        <Botao variante="neutro" compacto onClick={aoFechar} aria-label={`${CONFERIR.fechar} os valores lidos sem dúvida${variasPaginas ? ` da página ${pagina.numero}` : ''}`}>
          {CONFERIR.fechar}
        </Botao>
      </header>
      {aoMudar ? <p className={css.intro}>{telefone ? CONFERIR.aceitosIntroTelefone : CONFERIR.aceitosIntro}</p> : null}
      <div className={css.lidos} ref={lista} style={telefone ? undefined : { gridTemplateRows: `repeat(${Math.ceil(n / 3)}, auto)` }}>
        {pagina.semDuvida.map((item) => {
          const valor = item.valorQueEntra === null ? null : guardadoNaTela(item, item.valorQueEntra)
          const [numero, unidade] = valor === null ? ['', ''] : [valor.split(' ')[0] ?? '', item.unidadeGuardada ?? '']
          const podeMudar = aoMudar !== undefined && podeDigitar(item)
          const naoGuardado = falhaDe(item.id) !== null
          const conteudo = (
            <>
              <span className={css.aceitoNome} data-nome="">
                {item.nome}
              </span>
              <span className={css.aceitoLinha}>
                <span className={css.aceitoValor}>{numero || (item.decisao === 'nao_e_exame' ? CONFERIR.naoEExameNaLista : '')}</span>
                {unidade ? <span className={css.aceitoUnidade}>{unidade}</span> : null}
                {naoGuardado ? <span className={css.naoGuardado}>{CONFERIR.naoGuardado}</span> : null}
                {podeMudar ? <span className={css.mudar}>{CONFERIR.mudar}</span> : null}
              </span>
            </>
          )
          if (!podeMudar) {
            return (
              <div key={item.id} className={css.aceito}>
                {conteudo}
              </div>
            )
          }
          return (
            <button
              key={item.id}
              type="button"
              className={css.aceito}
              data-abre=""
              data-valor={item.id}
              aria-expanded={mudando === item.id}
              aria-label={`${item.nome}, ${valor ?? ''}${naoGuardado ? `, ${CONFERIR.naoGuardado}` : ''}. ${CONFERIR.mudar}`}
              onClick={() => {
                setMudando(item.id)
                setRascunho(valorParaOCampo(item))
              }}
            >
              {conteudo}
            </button>
          )
        })}
      </div>
      {itemMudando && aoMudar ? (
        <div className={`${css.editor} ${comum.entra}`}>
          <h4 className={css.editorTitulo}>{CONFERIR.mudarValor(itemMudando.nome)}</h4>
          <EditorDoValor
            key={itemMudando.id}
            item={itemMudando}
            rascunho={rascunho}
            aoMudarRascunho={setRascunho}
            telefone={telefone}
            guardando={guardandoId(itemMudando.id)}
            falha={falhaDe(itemMudando.id)}
            aoGuardar={(valor) =>
              aoMudar(itemMudando, valor).then((guardou) => {
                // Só fecha quando o back aceitou: na falha, o editor fica com o erro e o que foi digitado.
                if (guardou) fechar(itemMudando.id)
              })
            }
            aoCancelar={() => {
              aoDesistir?.(itemMudando)
              fechar(itemMudando.id)
            }}
          />
        </div>
      ) : null}
    </Folha>
  )
}

/** O campo de mudar um valor lido sem dúvida: o mesmo campo do valor da vez; pergunta só quando o ponto deixa dúvida. */
function EditorDoValor({
  item,
  rascunho,
  aoMudarRascunho,
  telefone,
  guardando,
  falha,
  aoGuardar,
  aoCancelar,
}: {
  item: ItemDaConferencia
  rascunho: string
  aoMudarRascunho: (texto: string) => void
  telefone: boolean
  guardando: boolean
  falha: ErroDaApi | null
  aoGuardar: (valorCorrigido: number) => Promise<void>
  aoCancelar: () => void
}) {
  const [invalido, setInvalido] = useState(false)
  const [perguntando, setPerguntando] = useState(false)
  const [pedidoDeFoco, setPedidoDeFoco] = useState(0)
  const campo = useRef<HTMLInputElement | null>(null)
  useEffect(() => campo.current?.focus(), [])
  const avaliacao = avaliarDigitado(item, rascunho, { perguntarSeIgualAoLido: false })
  const nota = notaDoDigitado(item, rascunho)
  const guardar = () => {
    if (guardando) return
    if (avaliacao.tipo === 'guardar') void aoGuardar(avaliacao.valorCorrigido)
    else if (avaliacao.tipo === 'perguntar') setPerguntando(true)
    else if (avaliacao.tipo === 'invalido') setInvalido(true)
  }
  const confirmar = (digitado: number) => {
    const outraVez = avaliarDigitado(item, rascunho, { confirmado: digitado, perguntarSeIgualAoLido: false })
    setPerguntando(false)
    if (outraVez.tipo === 'guardar') void aoGuardar(outraVez.valorCorrigido)
  }
  const cancelar = () => {
    // A decisão a caminho não é interrompida: o editor espera a resposta para dizer se guardou.
    if (!guardando) aoCancelar()
  }
  const lido = lidoNaTela(item)
  return (
    <>
      {lido ? <p className={css.ajuda}>{`${CONFERIR.leu} ${lido}.`}</p> : null}
      <Campo
        ref={campo}
        className={css.campoDaVez}
        rotulo={rotuloDoCampo(item, formaDaDecisao(item))}
        valor={rascunho}
        aoMudar={(texto) => {
          setInvalido(false)
          setPerguntando(false)
          aoMudarRascunho(texto)
        }}
        mascara="numero"
        unidade={item.unidadeDoCampo ?? undefined}
        largura={telefone ? undefined : 200}
        enterKeyHint="done"
        onKeyDown={(evento) => {
          if (evento.key === 'Enter') {
            evento.preventDefault()
            if (perguntando) setPedidoDeFoco((n) => n + 1)
            else guardar()
          } else if (evento.key === 'Escape') cancelar()
        }}
        aoLado={
          <>
            <Botao
              alto={telefone}
              aria-disabled={(avaliacao.tipo !== 'guardar' && avaliacao.tipo !== 'perguntar') || undefined}
              carregando={guardando}
              textoCarregando={CONFERIR.guardando}
              onClick={guardar}
            >
              {falha ? CONFERIR.tentarDeNovo : CONFERIR.guardar}
            </Botao>
            <Botao variante="neutro" aria-disabled={guardando || undefined} onClick={cancelar}>
              {CONFERIR.cancelar}
            </Botao>
          </>
        }
        nota={nota ? <TextoDaNota nota={nota} item={item} /> : undefined}
        erro={invalido ? CONFERIR.naoNumero : undefined}
        ajuda={nota || perguntando ? undefined : telefone ? CONFERIR.ajudaTelefone : CONFERIR.ajuda}
      />
      {perguntando && avaliacao.tipo === 'perguntar' ? (
        <PerguntaAntesDeGuardar
          pergunta={avaliacao}
          item={item}
          aoConfirmar={confirmar}
          pedidoDeFoco={pedidoDeFoco}
          aoEscreverDeNovo={() => {
            setPerguntando(false)
            aoMudarRascunho('')
            campo.current?.focus()
          }}
        />
      ) : null}
      {falha ? <FalhaAoGuardar falha={falha} rascunho={rascunho} /> : null}
    </>
  )
}

/** Um trecho de texto no fim do fio (a nota que diz o que acontece ao confirmar). */
export function NotaNoFio({ children }: { children: ReactNode }) {
  return <p className={css.nota}>{children}</p>
}
