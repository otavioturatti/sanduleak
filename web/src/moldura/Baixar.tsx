// Baixar com o código do dia (maquetes/40-exames.html, quadros baixar-c, baixar-erro-c, baixar-travado-c,
// muitos-pedidos-c e baixar-t): o laudo em Exames, a cópia do laudo no registro e a linha do tempo em PDF. É uma
// conversa só: a tela tenta baixar; se este aparelho já confirmou o código hoje, baixa direto; senão o back pede o
// código e a tela manda o SMS uma vez só. O back não diz quantas tentativas sobram (são 5): a tela conta os erros,
// e pedir outro código não zera a conta. Exames mostra a conversa no balão do valor (telas/exames/Baixar.tsx); o
// resto, numa folha por cima da tela (BotaoDeBaixar).
import { useCallback, useEffect, useRef, useState } from 'react'
import { salvarNoAparelho, useBaixar, usePedirCodigoDoDia } from '../api/consultas.ts'
import { ehErroDaApi } from '../api/erros.ts'
import type { OQueBaixar } from '../api/modelos.ts'
import comum from '../estilo/comum.module.css'
import { BAIXAR } from '../textos/baixar.ts'
import { ERROS_POR_CODIGO, ERROS_POR_TIPO, textoDoErro } from '../textos/erros.ts'
import { Aviso, Botao, CampoDeCodigo, Dialogo, type VarianteDoBotao } from '../ui/index.ts'
import css from './baixar.module.css'

const TENTATIVAS = 5
const ESPERA_DEPOIS_DOS_ERROS = 10 * 60_000

/**
 * parado: nada pedido. conferindo: a primeira tentativa, sem código. pedindo: o SMS sendo pedido. codigo: o campo
 * do código. baixando: o código foi e o arquivo vem. travado: um contato da conta mudou há menos de 24 horas.
 * muitos: pedidos demais desta rede. falha: outra falha. baixado: o arquivo foi entregue ao navegador.
 */
export type FaseDoBaixar = 'parado' | 'conferindo' | 'pedindo' | 'codigo' | 'baixando' | 'travado' | 'muitos' | 'falha' | 'baixado'

export interface ControleDoBaixar {
  fase: FaseDoBaixar
  /** O que está sendo baixado (o laudo, a linha do tempo). */
  oQue: OQueBaixar | null
  codigo: string
  setCodigo: (codigo: string) => void
  /** O último código digitado não foi aceito. */
  errou: boolean
  /** Cinco erros: o código parou de valer e um novo só sai 10 minutos depois do último. */
  esgotado: boolean
  /** O SMS acabou de sair ("Mandamos agora"). */
  agora: boolean
  falha: unknown
  comecar: (oQue: OQueBaixar) => void
  confirmar: () => void
  pedirOutro: () => void
  parar: () => void
}

/** A conversa do download, uma por tela: a conta de erros vale para o código da sessão, não para um arquivo. */
export function useBaixarComCodigo(): ControleDoBaixar {
  const baixar = useBaixar()
  const pedir = usePedirCodigoDoDia()
  const [fase, setFase] = useState<FaseDoBaixar>('parado')
  const [oQue, setOQue] = useState<OQueBaixar | null>(null)
  const [codigo, setCodigo] = useState('')
  const [errou, setErrou] = useState(false)
  const [agora, setAgora] = useState(false)
  const [falha, setFalha] = useState<unknown>(null)
  const erros = useRef(0)
  const ultimoCodigoEm = useRef(0)
  // A resposta que chega depois de a pessoa desistir não muda a tela.
  const vez = useRef(0)

  const esgotado = erros.current >= TENTATIVAS && Date.now() - ultimoCodigoEm.current < ESPERA_DEPOIS_DOS_ERROS

  const tratar = useCallback((erro: unknown, minhaVez: number) => {
    if (vez.current !== minhaVez) return
    if (ehErroDaApi(erro)) {
      if (erro.codigo === 'downloads_travados') return setFase('travado')
      if (erro.tipo === 'limite') return setFase('muitos')
      if (erro.codigo === 'codigo_invalido' || erro.codigo === 'codigo_desconhecido') {
        erros.current += 1
        setErrou(true)
        setAgora(false)
        return setFase('codigo')
      }
    }
    setFalha(erro)
    setFase('falha')
  }, [])

  const pedirCodigo = useCallback(
    (minhaVez: number) => {
      setFase('pedindo')
      pedir.mutate(undefined, {
        onSuccess: () => {
          if (vez.current !== minhaVez) return
          // Passados os 10 minutos depois dos 5 erros, o código novo volta a ter as 5 tentativas.
          if (erros.current >= TENTATIVAS) erros.current = 0
          ultimoCodigoEm.current = Date.now()
          setCodigo('')
          setErrou(false)
          setAgora(true)
          setFase('codigo')
        },
        onError: (erro) => tratar(erro, minhaVez),
      })
    },
    [pedir, tratar],
  )

  const salvar = useCallback(
    (alvo: OQueBaixar, comCodigo: string | undefined, minhaVez: number) => {
      baixar.mutate(
        { oQue: alvo, ...(comCodigo === undefined ? {} : { codigo: comCodigo }) },
        {
          onSuccess: (arquivo) => {
            if (vez.current !== minhaVez) return
            salvarNoAparelho(arquivo)
            setFase('baixado')
          },
          onError: (erro) => {
            if (vez.current !== minhaVez) return
            // Sem o código de hoje confirmado nesta sessão, o back pede o código: a tela manda o SMS uma vez.
            if (comCodigo === undefined && ehErroDaApi(erro) && erro.codigo === 'codigo_do_dia') return pedirCodigo(minhaVez)
            tratar(erro, minhaVez)
          },
        },
      )
    },
    [baixar, pedirCodigo, tratar],
  )

  const comecar = useCallback(
    (alvo: OQueBaixar) => {
      const minhaVez = ++vez.current
      setOQue(alvo)
      setFalha(null)
      setFase('conferindo')
      salvar(alvo, undefined, minhaVez)
    },
    [salvar],
  )

  const confirmar = useCallback(() => {
    if (!oQue || esgotado || fase === 'baixando') return
    const minhaVez = ++vez.current
    setFase('baixando')
    salvar(oQue, codigo, minhaVez)
  }, [codigo, oQue, esgotado, fase, salvar])

  const pedirOutro = useCallback(() => {
    if (esgotado) return
    pedirCodigo(++vez.current)
  }, [esgotado, pedirCodigo])

  const parar = useCallback(() => {
    vez.current += 1
    setFase('parado')
    setErrou(false)
    setCodigo('')
  }, [])

  return { fase, oQue, codigo, setCodigo, errou, esgotado, agora, falha, comecar, confirmar, pedirOutro, parar }
}

/** As fases em que o balão de Exames (ou a folha do telefone) mostra o download no lugar do valor. */
export function mostraOBaixar(fase: FaseDoBaixar): boolean {
  return fase === 'codigo' || fase === 'baixando' || fase === 'travado' || fase === 'muitos' || fase === 'falha'
}

/** O que fica embaixo do botão quando o download parou fora da folha: travado, muitos pedidos ou outra falha. */
function textoDaParada(controle: ControleDoBaixar) {
  if (controle.fase === 'travado') return ERROS_POR_CODIGO.downloads_travados
  if (controle.fase === 'muitos') return ERROS_POR_TIPO.limite
  if (controle.fase === 'falha') return textoDoErro(controle.falha)
  return null
}

export interface PropsDoBotaoDeBaixar {
  oQue: OQueBaixar
  /** O texto do botão ("Baixar a cópia", "Baixar a linha do tempo em PDF"). */
  rotulo: string
  /** O título da folha do código ("Baixar a cópia do laudo"). */
  titulo: string
  variante?: VarianteDoBotao
  cheio?: boolean
  className?: string
}

/** "14h20": a hora como se fala, na frase de baixado. */
export function horaComoSeFala(instante: Date): string {
  return `${instante.getHours()}h${String(instante.getMinutes()).padStart(2, '0')}`
}

/**
 * O botão que baixa, e a folha do código por cima da tela quando o back pede o código do dia. Depois de baixar, uma
 * frase no lugar diz que baixou e a que horas, e o leitor de tela ouve (a região existe vazia desde o começo, para o
 * texto que entra ser lido). Sem aviso solto no canto, sem cor nem ícone de sucesso.
 */
export function BotaoDeBaixar({ oQue, rotulo, titulo, variante = 'contorno', cheio, className }: PropsDoBotaoDeBaixar) {
  const controle = useBaixarComCodigo()
  const { fase } = controle
  const [baixadoEm, setBaixadoEm] = useState<Date | null>(null)
  useEffect(() => {
    if (fase === 'baixado') setBaixadoEm(new Date())
  }, [fase])
  const aberta = fase === 'pedindo' || fase === 'codigo' || fase === 'baixando'
  const parada = textoDaParada(controle)
  const erroDoCampo = controle.esgotado ? (
    <>
      <strong>{BAIXAR.esgotadoTitulo}</strong> {BAIXAR.esgotado}
    </>
  ) : controle.errou ? (
    <>
      <strong>{ERROS_POR_CODIGO.codigo_invalido.titulo}.</strong> {BAIXAR.cincoErros}
    </>
  ) : undefined
  return (
    <div className={className}>
      <Botao
        variante={variante}
        cheio={cheio}
        carregando={fase === 'conferindo'}
        textoCarregando={BAIXAR.conferindo}
        onClick={() => controle.comecar(oQue)}
      >
        {rotulo}
      </Botao>
      <p role="status" className={css.feito}>
        {fase === 'baixado' && baixadoEm ? (
          <span className={comum.entra}>
            <strong>{BAIXAR.baixadoAs(horaComoSeFala(baixadoEm))}</strong> {BAIXAR.baixado}
          </span>
        ) : null}
      </p>
      {parada ? (
        <Aviso tom="falha" titulo={parada.titulo} className={css.parada}>
          {parada.oQueFazer}
          {fase === 'muitos' ? ` ${BAIXAR.muitosContexto}` : ''}
        </Aviso>
      ) : null}
      <Dialogo
        aberto={aberta}
        aoFechar={controle.parar}
        titulo={titulo}
        fechaNoVeu={false}
        acoes={
          <>
            <Botao
              onClick={controle.confirmar}
              disabled={controle.codigo.length !== 6 || controle.esgotado || fase === 'pedindo'}
              carregando={fase === 'baixando'}
              textoCarregando={BAIXAR.baixando}
            >
              {BAIXAR.confirmar}
            </Botao>
            <Botao variante="neutro" onClick={controle.parar} aria-label={BAIXAR.cancelarLeitor}>
              {BAIXAR.cancelar}
            </Botao>
          </>
        }
      >
        <p className={css.texto}>{controle.agora ? BAIXAR.mandamosAgora : BAIXAR.mandamos}</p>
        <CampoDeCodigo rotulo={BAIXAR.rotulo} valor={controle.codigo} aoMudar={controle.setCodigo} erro={erroDoCampo} className={css.campo} />
        <Botao
          variante="neutro"
          className={css.outro}
          carregando={fase === 'pedindo'}
          textoCarregando={BAIXAR.mandando}
          disabled={controle.esgotado}
          onClick={controle.pedirOutro}
        >
          {BAIXAR.outro}
        </Botao>
      </Dialogo>
    </div>
  )
}
