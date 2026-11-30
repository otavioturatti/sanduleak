// Escrever uma observação (maquetes/50-escola.html: observacao, limite, falhou, inativa) e, com ?ver=todas, a lista
// inteira das observações desta conta (todas-c). As duas são telas de tarefa da escola: topo curto, "Voltar".
// A observação não pode ser editada nem apagada depois: o back não tem rota para isso. Nenhuma falha esvazia o
// campo; a única exceção é a entrada que fecha por falta de uso (moldura/SaidaPorFaltaDeUso.tsx, que a Guarda monta
// em toda tela da escola e que avisa antes que o texto começado se perde).
import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useBlocker, useNavigate, useSearchParams } from 'react-router'
import { useEscreverObservacao, useVisaoDaEscola } from '../../api/consultas.ts'
import { ehErroDaApi } from '../../api/erros.ts'
import type { Observacao as ObservacaoDoModelo } from '../../api/modelos.ts'
import { primeiroNomeDe } from '../../dominio/formatar.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { Carregando } from '../../moldura/Carregando.tsx'
import { ehSaidaDaSessao, useTextoNaoGuardado } from '../../moldura/fimDaSessao.ts'
import { useFocoAoAbrir } from '../../moldura/foco.ts'
import { ehFalhaAmbigua } from '../../moldura/pedidos.ts'
import { useCriancaDaRota } from '../../moldura/Sessao.tsx'
import { useAjustarTopo, useTituloDaAba } from '../../moldura/topoDaCasa.ts'
import { ACOES } from '../../textos/comuns.ts'
import { NAO_ENCONTRADO, textoDoErro } from '../../textos/erros.ts'
import { TITULO_DA_ABA } from '../../textos/sessao.ts'
import { Aviso, Botao, Campo, CampoDeTexto, Dialogo, Doca, Fio, FioData, FioItem, Folha, LinkBotao } from '../../ui/index.ts'
import { type ObservacaoGuardada } from './comum.ts'
import escola from './escola.module.css'
import { Nota } from './Nota.tsx'
import css from './observacao.module.css'
import { dataNoFio, hojeNoTopo } from './quando.ts'
import {
  acharGuardada,
  conferirObservacao,
  LIMITE_DO_TEXTO,
  oQueCortar,
  temTextoNaoGuardado,
  type PedidoDaObservacao,
} from './regras.ts'

/** No computador, a vertical do fio da tarefa da escola: a coluna de 720 px começa 36 px à direita dela. */
const X_DA_TAREFA = 364
const RECUO_DA_COLUNA = 36
/**
 * A saída que nunca espera a pergunta de "Voltar sem guardar": a sessão que acabou (por falta de uso, em outra aba,
 * por um 401) ou a outra conta que entrou em outra aba. O "Sair" do alto pergunta, como qualquer link: o texto
 * começado não some sem aviso.
 */
const SAIDAS = /^\/entrar(\/|$)/

const numero = new Intl.NumberFormat('pt-BR')
const caracteres = (n: number) => `${numero.format(n)} ${n === 1 ? 'caractere' : 'caracteres'}`

export default function Observacao() {
  const [busca] = useSearchParams()
  return busca.get('ver') === 'todas' ? <TodasAsObservacoes /> : <NovaObservacao />
}

function quemLe(primeiroNome: string, telefone: boolean): string {
  const onde = `Quem lê: você e os responsáveis pela criança, na página de ${primeiroNome}.`
  return telefone ? onde : `${onde} Profissionais de saúde não veem.`
}

function NovaObservacao() {
  const { childId = '', crianca } = useCriancaDaRota()
  const telefone = useArranjo() === 'telefone'
  const primeiroNome = primeiroNomeDe(crianca?.nome ?? '')
  const casaDaEscola = `/c/${childId}/escola`
  useAjustarTopo({
    xDoFio: X_DA_TAREFA,
    apoio: `Observação de hoje, ${hojeNoTopo(telefone)}`,
    voltar: { para: casaDaEscola, texto: 'Voltar sem guardar' },
  })

  const [tema, setTema] = useState('')
  const [texto, setTexto] = useState('')
  const [tentou, setTentou] = useState(false)
  const [falha, setFalha] = useState<{ erro: unknown } | null>(null)
  // Conferindo, antes de mandar de novo, se a tentativa que falhou sem resposta clara chegou a ser guardada.
  const [conferindo, setConferindo] = useState<PedidoDaObservacao | null>(null)
  const semResposta = useRef<PedidoDaObservacao | null>(null)
  const escrever = useEscreverObservacao()
  const navegar = useNavigate()
  const liberado = useRef(false)
  const refDoTema = useRef<HTMLInputElement | null>(null)
  const refDoTexto = useRef<HTMLTextAreaElement | null>(null)
  const idDoFormulario = useId()
  const idDoTitulo = useId()
  useFocoAoAbrir(refDoTema)

  const conferencia = conferirObservacao(tema, texto)
  const passou = conferencia.temaPassou > 0 || conferencia.textoPassou > 0
  const faltaEscrever = tentou && (conferencia.temaVazio || conferencia.textoVazio)
  const comTexto = temTextoNaoGuardado(tema, texto)
  // O aviso de saída por falta de uso (na Guarda) diz que este texto se perde; a tela de entrar avisa se a sessão
  // cair sem pergunta. Só o fato de haver texto sai daqui, nunca o texto.
  useTextoNaoGuardado(comTexto)

  // Com texto escrito, sair pelo "Voltar" (ou por qualquer link) pergunta antes de descartar.
  const bloqueio = useBlocker(
    ({ currentLocation, nextLocation }) =>
      comTexto &&
      !liberado.current &&
      currentLocation.pathname !== nextLocation.pathname &&
      !SAIDAS.test(nextLocation.pathname) &&
      !ehSaidaDaSessao(nextLocation.state),
  )

  const voltarGuardada = (id: string, em: string) => {
    liberado.current = true
    semResposta.current = null
    const estado: ObservacaoGuardada = { observacaoGuardada: { id, em } }
    void navegar(casaDaEscola, { replace: true, state: estado })
  }

  const mandar = (pedido: PedidoDaObservacao) => {
    escrever.mutate(
      { childId, tema: pedido.tema, texto: pedido.texto },
      {
        onSuccess: ({ observacaoId }) => voltarGuardada(observacaoId, new Date().toISOString()),
        onError: (erro) => {
          // Sem resposta clara, o back pode ter guardado: a próxima tentativa confere antes de mandar de novo.
          if (ehFalhaAmbigua(erro)) semResposta.current = semResposta.current ?? pedido
          setFalha({ erro })
        },
      },
    )
  }

  const guardar = () => {
    if (passou || escrever.isPending || conferindo) return
    setTentou(true)
    if (conferencia.temaVazio) {
      refDoTema.current?.focus()
      return
    }
    if (conferencia.textoVazio) {
      refDoTexto.current?.focus()
      return
    }
    setFalha(null)
    const pedido: PedidoDaObservacao = { tema: tema.trim(), texto: texto.trim(), desde: Date.now() }
    const anterior = semResposta.current
    if (anterior && anterior.tema === pedido.tema && anterior.texto === pedido.texto) {
      setConferindo(anterior)
      return
    }
    // O texto mudou depois da falha: é outra observação, e a de antes, se foi guardada, já está na página.
    semResposta.current = null
    mandar(pedido)
  }

  const aoSubmeter = (evento: FormEvent<HTMLElement>) => {
    evento.preventDefault()
    guardar()
  }

  const depoisDeConferir = (resultado: { guardada: ObservacaoDoModelo | null } | { falha: unknown }) => {
    const pedido = conferindo
    setConferindo(null)
    if (!pedido) return
    if ('falha' in resultado) {
      setFalha({ erro: resultado.falha })
      return
    }
    if (resultado.guardada) {
      voltarGuardada(resultado.guardada.id, resultado.guardada.criadaEm)
      return
    }
    mandar(pedido)
  }

  // Ctrl+Enter (Cmd+Enter no Mac) guarda de dentro do texto, sem ir até o botão. Enter sozinho continua quebrando a linha.
  const atalhoNoTexto = (evento: KeyboardEvent<HTMLTextAreaElement>) => {
    if (evento.key !== 'Enter' || !(evento.ctrlKey || evento.metaKey)) return
    evento.preventDefault()
    guardar()
  }

  // Enter no tema leva ao texto: guardar com o texto ainda vazio só mostraria um problema.
  const enterNoTema = (evento: KeyboardEvent<HTMLInputElement>) => {
    if (evento.key !== 'Enter') return
    evento.preventDefault()
    refDoTexto.current?.focus()
  }

  const erroDoTema =
    conferencia.temaPassou > 0 ? (
      <>
        <strong>O tema passou {caracteres(conferencia.temaPassou)} do limite.</strong> Um tema tem até 100.
      </>
    ) : tentou && conferencia.temaVazio ? (
      'Escreva o tema: uma palavra ou frase curta.'
    ) : undefined
  const erroDoTexto =
    conferencia.textoPassou > 0 ? (
      telefone ? (
        <>
          <strong>Passou {caracteres(conferencia.textoPassou)} do limite.</strong> Corte um trecho para guardar; o texto
          continua aqui.
        </>
      ) : (
        <>
          <strong>O texto passou {caracteres(conferencia.textoPassou)} do limite.</strong> Uma observação tem até{' '}
          {numero.format(LIMITE_DO_TEXTO)}. Corte um trecho para guardar; o que você escreveu continua aqui.
        </>
      )
    ) : tentou && conferencia.textoVazio ? (
      'Escreva a observação antes de guardar.'
    ) : undefined

  // Um ponto aceso: onde está o problema, onde falhou ou, sem nada disso, o botão de guardar.
  const formularioAceso = passou || faltaEscrever
  const corte = oQueCortar(conferencia, telefone)
  const textoDaFalha = falha ? textoDoErro(falha.erro, 'escola') : null
  const falhaSemResposta = falha !== null && ehFalhaAmbigua(falha.erro)
  const botao = (extra?: { cheio?: boolean; alto?: boolean; className?: string }) => (
    <Botao
      type="submit"
      form={idDoFormulario}
      disabled={passou}
      carregando={escrever.isPending || conferindo !== null}
      textoCarregando={conferindo ? 'Conferindo' : 'Guardando'}
      {...extra}
    >
      Guardar observação
      {telefone && corte ? <span>{corte}</span> : null}
    </Botao>
  )

  return (
    <div className={css.coluna}>
      {telefone ? null : (
        <>
          <h2 className={css.titulo} id={idDoTitulo}>
            Nova observação
          </h2>
          <p className={css.quem}>{quemLe(primeiroNome, false)}</p>
        </>
      )}
      <Fio x={telefone ? 28 : -RECUO_DA_COLUNA} entre={telefone ? 12 : 20} continua={telefone} className={css.fio}>
        <FioItem
          key="formulario"
          estado={formularioAceso ? 'aceso' : 'normal'}
          py={telefone ? 31 : 33}
          className={css.item}
          data-ponto={formularioAceso ? 'aceso' : 'normal'}
        >
          <Folha
            como="form"
            nova
            id={idDoFormulario}
            className={css.formulario}
            onSubmit={aoSubmeter}
            aria-labelledby={idDoTitulo}
          >
            {telefone ? (
              <>
                <h2 className={css.titulo} id={idDoTitulo}>
                  Nova observação
                </h2>
                <p className={css.quem}>{quemLe(primeiroNome, true)}</p>
              </>
            ) : null}
            <Campo
              ref={refDoTema}
              rotulo="Tema"
              valor={tema}
              aoMudar={setTema}
              largura={380}
              autoComplete="off"
              onKeyDown={enterNoTema}
              erro={erroDoTema}
              ajuda={telefone ? 'Até 100 caracteres.' : 'Uma palavra ou frase curta, como Rotina ou Recreio. Até 100 caracteres.'}
            />
            <CampoDeTexto
              ref={refDoTexto}
              rotulo="Observação"
              valor={texto}
              aoMudar={setTexto}
              limite={LIMITE_DO_TEXTO}
              erro={erroDoTexto}
              className={css.campoDoTexto}
              onKeyDown={atalhoNoTexto}
            />
            {telefone ? <p className={css.notaDoFormulario}>Depois de guardada, não dá para editar nem apagar.</p> : null}
          </Folha>
        </FioItem>

        {textoDaFalha ? (
          <FioItem key="falhou" estado="aceso" fim={!telefone} py={25} className={css.item} data-ponto="aceso">
            {falhaSemResposta ? (
              <Aviso tom="falha" titulo="Não deu para saber se a observação foi guardada.">
                {textoDaFalha.titulo}. {textoDaFalha.oQueFazer} Ao tentar de novo, a tela confere antes, para não guardar
                duas vezes. O texto continua no campo.
              </Aviso>
            ) : (
              <Aviso tom="falha" titulo="A observação não foi guardada.">
                {textoDaFalha.titulo}. {textoDaFalha.oQueFazer} O texto continua no campo.
              </Aviso>
            )}
            {telefone ? null : <div className={css.depoisDaFalha}>{botao()}</div>}
          </FioItem>
        ) : telefone ? null : (
          <FioItem
            key="guardar"
            estado={passou ? 'futuro' : formularioAceso ? 'normal' : 'aceso'}
            fim
            py={22}
            className={css.confirmar}
            data-ponto={passou ? 'futuro' : formularioAceso ? 'normal' : 'aceso'}
          >
            {botao()}
            <p>{corte ?? 'Depois de guardada, a observação não pode ser editada nem apagada.'}</p>
          </FioItem>
        )}
      </Fio>

      {telefone ? (
        <Doca tom="claro" ponto={passou ? 'futuro' : formularioAceso || textoDaFalha ? 'normal' : 'aceso'}>
          {botao({ cheio: true, alto: true, className: css.botaoDaDoca })}
        </Doca>
      ) : null}

      <Dialogo
        aberto={bloqueio.state === 'blocked'}
        aoFechar={() => {
          if (bloqueio.state === 'blocked') bloqueio.reset()
        }}
        fechaNoVeu={false}
        titulo="Sair sem guardar?"
        acoes={
          <>
            <Botao
              onClick={() => {
                if (bloqueio.state === 'blocked') bloqueio.reset()
              }}
            >
              Continuar escrevendo
            </Botao>
            <Botao
              variante="contorno"
              onClick={() => {
                if (bloqueio.state === 'blocked') bloqueio.proceed()
              }}
            >
              Sair sem guardar
            </Botao>
          </>
        }
      >
        <p>A observação que você começou não fica guardada em lugar nenhum.</p>
      </Dialogo>

      {conferindo ? <ConferirSeFoiGuardada childId={childId} pedido={conferindo} aoTerminar={depoisDeConferir} /> : null}
    </div>
  )
}

/**
 * Busca as observações de novo e diz se a tentativa que falhou sem resposta chegou a ser guardada. Só existe durante
 * a conferência: a leitura da página da escola entra no registro de acessos, e não é feita sem motivo.
 */
function ConferirSeFoiGuardada({
  childId,
  pedido,
  aoTerminar,
}: {
  childId: string
  pedido: PedidoDaObservacao
  aoTerminar: (resultado: { guardada: ObservacaoDoModelo | null } | { falha: unknown }) => void
}) {
  const visao = useVisaoDaEscola(childId)
  const avisou = useRef(false)
  const terminar = useRef(aoTerminar)
  terminar.current = aoTerminar
  useEffect(() => {
    let viva = true
    // Sem cancelar a busca que já estiver andando: uma leitura só.
    void visao.refetch({ cancelRefetch: false }).then((resultado) => {
      if (!viva || avisou.current) return
      avisou.current = true
      if (resultado.data && !resultado.error) terminar.current({ guardada: acharGuardada(resultado.data.observacoes, pedido) })
      else terminar.current({ falha: resultado.error })
    })
    return () => {
      viva = false
    }
  }, [])
  return null
}

/** A lista inteira das observações desta conta, da mais nova à mais antiga. Tela de leitura: sem ponto aceso. */
function TodasAsObservacoes() {
  const { childId = '', crianca } = useCriancaDaRota()
  const telefone = useArranjo() === 'telefone'
  const primeiroNome = primeiroNomeDe(crianca?.nome ?? '')
  const casaDaEscola = `/c/${childId}/escola`
  useAjustarTopo({
    xDoFio: X_DA_TAREFA,
    apoio: 'Todas as suas observações',
    voltar: { para: casaDaEscola, texto: `Voltar à página de ${primeiroNome}` },
  })
  useTituloDaAba(TITULO_DA_ABA.observacoes)
  const visao = useVisaoDaEscola(childId)
  const idDaFalha = useId()

  let corpo
  if (visao.error) {
    const naoAchou = ehErroDaApi(visao.error) && visao.error.tipo === 'nao_encontrado'
    const texto = naoAchou ? NAO_ENCONTRADO : textoDoErro(visao.error, 'escola')
    corpo = (
      <Fio x={telefone ? 28 : -RECUO_DA_COLUNA} className={css.fio}>
        <FioItem estado="futuro" fim py={telefone ? 30 : 38} className={css.item}>
          <Folha como="section" className={css.falha} aria-labelledby={idDaFalha}>
            <h3 id={idDaFalha} className={css.falhaTitulo}>
              {texto.titulo}
            </h3>
            <p className={css.falhaTexto} role="alert">
              {texto.oQueFazer}
            </p>
            <div className={css.falhaAcoes}>
              {naoAchou ? (
                <LinkBotao to="/criancas">Ver a lista de crianças</LinkBotao>
              ) : (
                <Botao onClick={() => void visao.refetch()} carregando={visao.isFetching} textoCarregando="Buscando">
                  {ACOES.tentarDeNovo}
                </Botao>
              )}
            </div>
          </Folha>
        </FioItem>
      </Fio>
    )
  } else if (!visao.data) {
    return <Carregando texto="Buscando as suas observações" />
  } else {
    const observacoes = visao.data.observacoes
      .filter((o) => o.daMinhaConta)
      .sort((a, b) => Date.parse(b.criadaEm) - Date.parse(a.criadaEm))
    corpo = (
      <Fio x={telefone ? 28 : -RECUO_DA_COLUNA} entre={12} className={css.fio}>
        {observacoes.length === 0 ? (
          <FioItem key="nenhuma" estado="futuro" fim py={13} className={css.item}>
            <p className={css.vazia}>Nenhuma observação ainda.</p>
          </FioItem>
        ) : (
          observacoes.map((o, i) => {
            const data = dataNoFio(o.criadaEm)
            return (
              <FioItem key={o.id} fim={i === observacoes.length - 1} py={24} className={css.item}>
                {telefone ? null : <FioData principal={data.principal} apoio={data.apoio} className={css.data} />}
                <Nota observacao={o} semDia={!telefone} className={escola.notaNaLista} />
              </FioItem>
            )
          })
        )}
      </Fio>
    )
  }

  const total = visao.data?.observacoes.filter((o) => o.daMinhaConta).length ?? 0
  return (
    <div className={css.coluna}>
      <div className={css.cabecalho}>
        <h2 className={css.titulo}>As observações que você escreveu</h2>
        {visao.data ? (
          <p className={css.quem}>
            {total === 1 ? '1 observação.' : `${numero.format(total)} observações, da mais nova à mais antiga.`} Quem lê:
            você e os responsáveis pela criança, na página de {primeiroNome}.
          </p>
        ) : null}
      </div>
      {corpo}
    </div>
  )
}
