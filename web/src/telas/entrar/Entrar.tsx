// /entrar: pedir o link de entrada (e-mail e celular, como o back exige) e, depois, "link pedido".
// maquetes/60-entrar.html, quadros entrar-c, entrar-t, muitos-pedidos-c, enviado-c e enviado-t.
// O link do e-mail chega aqui com o token no fragmento ("/entrar#t=..."): esta tela passa para /entrar/link,
// onde só o clique em Entrar abre a sessão.
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Navigate, useLocation } from 'react-router'
import { usePedirLink } from '../../api/consultas.ts'
import type { ErroDaApi } from '../../api/erros.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { useFolhaAVistaComOTeclado } from '../../estilo/teclado.ts'
import { avisarTextoPerdido, esquecerFimDaSessao, verFimDaSessao } from '../../moldura/fimDaSessao.ts'
import { useFocoAoAbrir } from '../../moldura/foco.ts'
import { AvisoDeSaidaPendente, useTentarSairDeNovo } from '../../moldura/SaidaPendente.tsx'
import { FIM_DA_SESSAO } from '../../textos/sessao.ts'
import { Aviso, Botao, Campo, CeuInteiro, ConstelacaoNoCeu, FioNoCeu, PassoNoCeu, TarefaNoCeu } from '../../ui/index.ts'
import fl from './folha.module.css'
import { celularParaEnviar, errosDoPedido, temErro, textoDaFalhaNaEntrada, type ErrosDoPedido } from './regras.ts'

/** Antes de haver conta, a constelação é o retrato do produto: as três estrelas presentes. */
export function ConstelacaoDoProduto() {
  return (
    <ConstelacaoNoCeu
      rotulo="Quem cuida de cada criança"
      estrelas={{ familia: 'presente', saude: 'presente', escola: 'presente' }}
      quem={{ familia: 'guarda o histórico', saude: 'envia e confere', escola: 'vê o essencial' }}
    />
  )
}

/** A falha do pedido, dita dentro da folha: o que houve e o que fazer. */
export function FalhaNaFolha({ erro, onde, id, colada }: { erro: ErroDaApi; onde: 'pedido' | 'codigo'; id?: string; colada?: boolean }) {
  const texto = textoDaFalhaNaEntrada(erro, onde)
  return (
    <Aviso tom="nota" role="alert" id={id} className={[fl.falha, colada ? fl.colada : null].filter(Boolean).join(' ')} titulo={`${texto.titulo}.`}>
      {texto.oQueFazer}
    </Aviso>
  )
}

export default function Entrar() {
  const { hash } = useLocation()
  if (/[#&]t=/.test(hash)) return <Navigate to={`/entrar/link${hash}`} replace />
  return <PedirLink />
}

function PedirLink() {
  const telefone = useArranjo() === 'telefone'
  const [email, setEmail] = useState('')
  const [celular, setCelular] = useState('')
  const [erros, setErros] = useState<ErrosDoPedido>({})
  const [enviadoPara, setEnviadoPara] = useState<string | null>(null)
  const [pedidoDeNovo, setPedidoDeNovo] = useState(false)
  const pedir = usePedirLink()
  const campoDoEmail = useRef<HTMLInputElement | null>(null)
  const campoDoCelular = useRef<HTMLInputElement | null>(null)
  const formulario = useRef<HTMLFormElement | null>(null)
  const tituloDoEnviado = useRef<HTMLHeadingElement | null>(null)
  useFolhaAVistaComOTeclado(formulario, telefone)
  const voltouParaTrocar = useRef(false)
  // No computador, o e-mail já abre com o foco (no telefone, o teclado cobriria a tela antes da leitura).
  useFocoAoAbrir(campoDoEmail)
  // A sessão caiu (outra aba saiu, um 401) com uma observação escrita e não guardada: a tela diz, uma vez. Só o fato,
  // nunca o texto. O aviso de falta de uso já disse antes de fechar, e aí não repete.
  const [fim] = useState(verFimDaSessao)
  useEffect(() => {
    esquecerFimDaSessao()
  }, [])
  // A saída por falta de uso que o back não confirmou: a tela diz e tenta de novo quando a conexão volta.
  const saidaPendente = useTentarSairDeNovo()

  // A tela troca de passo sem trocar de endereço: o foco vai junto, para o teclado e o leitor de tela.
  useEffect(() => {
    if (enviadoPara !== null) tituloDoEnviado.current?.focus()
    else if (voltouParaTrocar.current) campoDoEmail.current?.focus()
  }, [enviadoPara])

  const aoPedir = (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault()
    if (pedir.isPending) return
    const achados = errosDoPedido(email, celular)
    setErros(achados)
    if (temErro(achados)) {
      ;(achados.email ? campoDoEmail : campoDoCelular).current?.focus()
      return
    }
    const limpo = email.trim()
    pedir.mutate(
      { email: limpo, celular: celularParaEnviar(celular) },
      {
        onSuccess: () => {
          setPedidoDeNovo(false)
          setEnviadoPara(limpo)
        },
      },
    )
  }

  const pedirOutro = () => {
    if (enviadoPara === null || pedir.isPending) return
    pedir.mutate({ email: enviadoPara, celular: celularParaEnviar(celular) }, { onSuccess: () => setPedidoDeNovo(true) })
  }

  const trocarOEmail = () => {
    voltouParaTrocar.current = true
    pedir.reset()
    setPedidoDeNovo(false)
    setEnviadoPara(null)
  }

  const falha = pedir.error

  if (enviadoPara !== null) {
    return (
      <CeuInteiro
        key="enviado"
        nomeDaPagina="Link pedido"
        titulo="Agora, o seu e-mail."
        apoio={
          telefone
            ? 'O navegador em que você tocar em Entrar fica com a entrada.'
            : 'Procure a mensagem que começa com “Para entrar no Sanduleak”. O navegador em que você clicar em Entrar fica com a entrada.'
        }
        constelacao={<ConstelacaoDoProduto />}
      >
        <FioNoCeu x={0}>
          <PassoNoCeu titulo="Link pedido" detalhe={`Para ${enviadoPara}`} />
          <TarefaNoCeu rotuloPor="enviado-titulo">
            <h2 id="enviado-titulo" ref={tituloDoEnviado} tabIndex={-1}>
              Abra o link no seu e-mail
            </h2>
            <p>Se o endereço estiver certo, ele chega em alguns minutos.</p>
            <ul className={fl.listaFina}>
              <li>
                <b>Vale por 15 minutos</b> e serve uma vez só.
              </li>
              {telefone ? (
                <li>
                  <b>Abra neste celular</b> se é nele que você quer entrar.
                </li>
              ) : (
                <li>
                  <b>Abra no navegador em que quer entrar.</b> É ele que fica com a entrada.
                </li>
              )}
              {telefone ? (
                <li>
                  <b>Não chegou?</b> Confira o spam. Se não vier, fale com o time do Sanduleak.
                </li>
              ) : (
                <li>
                  <b>Não chegou?</b> Confira o spam e o endereço acima. Se ainda não chegar, fale com o time do Sanduleak.
                </li>
              )}
            </ul>
            {falha ? <FalhaNaFolha erro={falha} onde="pedido" /> : null}
            <p className={fl.feito} role="status">
              {pedidoDeNovo && !falha ? 'Pedimos outro link. Qualquer link ainda dentro dos 15 minutos serve.' : ''}
            </p>
            <div className={fl.acoes}>
              <Botao variante="contorno" alto={telefone} carregando={pedir.isPending} textoCarregando="Pedindo" onClick={pedirOutro}>
                Pedir outro link
              </Botao>
              <Botao variante="neutro" alto={telefone} onClick={trocarOEmail}>
                Trocar o e-mail
              </Botao>
            </div>
          </TarefaNoCeu>
          <PassoNoCeu
            futuro
            fim
            titulo="Digitar o código do SMS"
            detalhe={telefone ? 'Só na primeira vez neste navegador.' : 'Só na primeira vez em cada navegador.'}
          />
        </FioNoCeu>
      </CeuInteiro>
    )
  }

  return (
    <CeuInteiro
      key="pedir"
      nomeDaPagina="Entrar"
      tituloEhH1={false}
      titulo="O histórico de saúde da criança, guardado pela família."
      apoio={
        telefone ? undefined : (
          <>
            Quem cuida envia o documento que já tem.
            <br />A família decide quem vê.
          </>
        )
      }
      emFoco={!falha}
      constelacao={<ConstelacaoDoProduto />}
    >
      <FioNoCeu x={0}>
        <TarefaNoCeu rotuloPor="entrar-titulo" pulsa={!falha}>
          <form ref={formulario} onSubmit={aoPedir} noValidate>
            <h1 id="entrar-titulo">Entrar no Sanduleak</h1>
            {falha ? null : <p>Não há senha. O link chega no seu e-mail e vale por 15 minutos.</p>}
            <AvisoDeSaidaPendente aparelho={telefone ? 'celular' : 'computador'} controle={saidaPendente} className={fl.falha} />
            {avisarTextoPerdido(fim) ? (
              <Aviso tom="nota" titulo={FIM_DA_SESSAO.textoPerdidoTitulo} className={fl.falha}>
                {FIM_DA_SESSAO.textoPerdido}
              </Aviso>
            ) : null}
            <div className={fl.campos}>
              <Campo
                ref={campoDoEmail}
                rotulo="E-mail"
                type="email"
                autoComplete="email"
                inputMode="email"
                spellCheck={false}
                // O Enter do e-mail leva ao celular; o do celular pede o link: ninguém precisa procurar o botão.
                enterKeyHint="next"
                onKeyDown={(evento) => {
                  if (evento.key !== 'Enter') return
                  evento.preventDefault()
                  campoDoCelular.current?.focus()
                }}
                valor={email}
                aoMudar={(valor) => {
                  setEmail(valor)
                  if (erros.email) setErros({ ...erros, email: undefined })
                }}
                erro={erros.email}
                ajuda={telefone || falha ? undefined : 'O link de entrada chega aqui.'}
              />
              <Campo
                ref={campoDoCelular}
                rotulo="Celular, com DDD"
                type="tel"
                autoComplete="tel"
                inputMode="tel"
                enterKeyHint="go"
                valor={celular}
                aoMudar={(valor) => {
                  setCelular(valor)
                  if (erros.celular) setErros({ ...erros, celular: undefined })
                }}
                erro={erros.celular}
                ajuda={
                  // Com o aviso de muitos pedidos, a folha mostra só o que importa agora (quadro muitos-pedidos-c).
                  falha
                    ? undefined
                    : telefone
                      ? 'Na primeira entrada, o código vai para este número. Depois, para o celular da conta.'
                      : 'Na primeira entrada, o código vai para este número. Depois, para o celular da sua conta.'
                }
              />
            </div>
            {falha ? <FalhaNaFolha erro={falha} onde="pedido" id="entrar-falha" colada /> : null}
            <div className={fl.acoes}>
              <Botao
                type="submit"
                cheio={telefone}
                alto={telefone}
                carregando={pedir.isPending}
                textoCarregando="Pedindo o link"
                aria-describedby={falha ? 'entrar-falha' : undefined}
              >
                Pedir o link
              </Botao>
              {telefone ? null : (
                <p className={fl.lado}>
                  <strong>Recebeu um convite da família?</strong> Na primeira vez, entre pelo link do convite, não por aqui.
                </p>
              )}
            </div>
            {telefone ? (
              <p className={fl.convite}>
                <strong>Recebeu convite da família?</strong> Na primeira vez, entre pelo link do convite.
              </p>
            ) : null}
          </form>
        </TarefaNoCeu>
        <PassoNoCeu
          futuro
          titulo="Abrir o link no e-mail"
          detalhe={telefone ? 'No navegador em que você quer entrar.' : 'No navegador em que você quer entrar. Lá, clique em Entrar.'}
        />
        <PassoNoCeu
          futuro
          fim
          titulo="Digitar o código do SMS"
          detalhe={telefone ? 'Só na primeira vez neste navegador.' : 'Só na primeira vez em cada navegador.'}
        />
      </FioNoCeu>
    </CeuInteiro>
  )
}
