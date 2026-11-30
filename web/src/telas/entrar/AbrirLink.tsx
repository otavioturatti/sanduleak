// /entrar/link: o link do e-mail aberto. Só o clique em Entrar abre a sessão (o token vem no fragmento e só vai ao
// back com o clique), então programa que abre os links do e-mail sozinho não entra. Navegador já reconhecido entra
// direto; navegador novo recebe o código por SMS: 6 números, 5 tentativas, vence com o link (15 minutos).
// maquetes/60-entrar.html, quadros link-c, link-t, codigo-c, codigo-t, codigo-erro-c e vencido-t.
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { useConfirmarCodigo, useEntrarPeloLink } from '../../api/consultas.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { useFolhaAVistaComOTeclado } from '../../estilo/teclado.ts'
import { esquecerFimDaSessao, marcarSaidaPendente } from '../../moldura/fimDaSessao.ts'
import { avisarOutrasAbas } from '../../sessao/entreAbas.ts'
import { Botao, CampoDeCodigo, CeuInteiro, FioNoCeu, LinkBotao, PassoNoCeu, TarefaNoCeu } from '../../ui/index.ts'
import { ConstelacaoDoProduto, FalhaNaFolha } from './Entrar.tsx'
import fl from './folha.module.css'
import { codigoCompleto, erroDoCodigo, TENTATIVAS_DO_CODIGO, tokenDoEndereco } from './regras.ts'

/** Para onde a pessoa vai quando a entrada abre: a lista, que leva direto à criança quando há uma só. */
const DEPOIS_DE_ENTRAR = '/criancas'

type Etapa = 'link' | 'codigo' | 'vencido'

/**
 * A entrada abriu nesta aba. Apagar o que era de uma conta anterior (a memória das consultas e o que as telas guardam
 * fora dela) é da camada de dados (`aoEntrar`, em api/consultas.ts). Aqui fica só o que é da moldura: esquecer como a
 * sessão anterior terminou (a frase do texto perdido, a saída que o back não confirmou: o cookie agora é o de quem
 * entrou) e avisar as outras abas, que conferem se a conta mudou (moldura/Guarda.tsx).
 */
function useAoEntrar(): () => void {
  return () => {
    esquecerFimDaSessao()
    marcarSaidaPendente(false)
    avisarOutrasAbas('entrou')
  }
}

export default function AbrirLink() {
  const { hash, pathname, search } = useLocation()
  const navegar = useNavigate()
  // O segredo do link sai do endereço assim que é lido: fica só na memória desta tela, e nem a barra de endereço nem o
  // histórico da aba guardam o token (quem usar o "voltar" ou olhar o endereço depois não acha o link de entrada).
  const [token] = useState(() => tokenDoEndereco(hash))
  useEffect(() => {
    if (hash) void navegar({ pathname, search, hash: '' }, { replace: true })
  }, [hash, pathname, search, navegar])
  const [etapa, setEtapa] = useState<Etapa>(token ? 'link' : 'vencido')
  if (token === null || etapa === 'vencido') return <LinkVencido depoisDeUmPasso={token !== null} />
  if (etapa === 'codigo') return <DigitarCodigo token={token} aoVencer={() => setEtapa('vencido')} />
  return <CliqueQueEntra token={token} aoPedirCodigo={() => setEtapa('codigo')} aoVencer={() => setEtapa('vencido')} />
}

function CliqueQueEntra({ token, aoPedirCodigo, aoVencer }: { token: string; aoPedirCodigo: () => void; aoVencer: () => void }) {
  const telefone = useArranjo() === 'telefone'
  const entrar = useEntrarPeloLink()
  const navegar = useNavigate()
  const entrouNestaAba = useAoEntrar()

  const aoEntrar = () => {
    if (entrar.isPending) return
    entrar.mutate(
      { token },
      {
        onSuccess: (entrada) => {
          if (!entrada.entrou) return aoPedirCodigo()
          entrouNestaAba()
          void navegar(DEPOIS_DE_ENTRAR, { replace: true })
        },
        onError: (erro) => {
          if (erro.codigo === 'link_invalido') aoVencer()
        },
      },
    )
  }

  const falha = entrar.error && entrar.error.codigo !== 'link_invalido' ? entrar.error : null

  return (
    <CeuInteiro
      nomeDaPagina="Abrir o link de entrada"
      titulo="Você abriu o link de entrada."
      apoio={telefone ? undefined : 'Falta o seu clique: é ele que diz que foi você.'}
      constelacao={<ConstelacaoDoProduto />}
    >
      <FioNoCeu x={0}>
        <PassoNoCeu titulo="Link pedido" detalhe="Chegou no seu e-mail." />
        <TarefaNoCeu rotuloPor="link-titulo" pulsa={!falha}>
          <h2 id="link-titulo">{telefone ? 'Entrar neste celular' : 'Entrar neste computador'}</h2>
          <p>{telefone ? 'Toque em Entrar para continuar neste celular.' : 'Clique em Entrar. Este navegador fica com a entrada.'}</p>
          {falha ? <FalhaNaFolha erro={falha} onde="pedido" id="link-falha" /> : null}
          <div className={fl.acoes}>
            <Botao
              cheio={telefone}
              alto={telefone}
              carregando={entrar.isPending}
              textoCarregando="Entrando"
              onClick={aoEntrar}
              aria-describedby={falha ? 'link-falha' : undefined}
            >
              Entrar
            </Botao>
            {telefone ? null : (
              <p className={fl.lado}>
                <strong>Não pediu?</strong> Feche a página: sem o clique, ninguém entra.
              </p>
            )}
          </div>
          {telefone ? <p className={fl.ajuda}>Não pediu este link? Feche esta página. Sem o toque, ninguém entra.</p> : null}
        </TarefaNoCeu>
        <PassoNoCeu futuro fim titulo="Digitar o código do SMS" detalhe="Se for a primeira vez neste navegador." />
      </FioNoCeu>
    </CeuInteiro>
  )
}

function DigitarCodigo({ token, aoVencer }: { token: string; aoVencer: () => void }) {
  const telefone = useArranjo() === 'telefone'
  const confirmar = useConfirmarCodigo()
  const navegar = useNavigate()
  const aoEntrar = useAoEntrar()
  const [codigo, setCodigo] = useState('')
  const [faltaNumero, setFaltaNumero] = useState(false)
  const [erradas, setErradas] = useState(0)
  const campo = useRef<HTMLInputElement | null>(null)
  const formulario = useRef<HTMLFormElement | null>(null)
  useFolhaAVistaComOTeclado(formulario, telefone)
  const titulo = useRef<HTMLHeadingElement | null>(null)

  // O passo mudou sem trocar de endereço: o foco vai para o título, e dele o teclado chega ao campo.
  useEffect(() => {
    titulo.current?.focus()
  }, [])

  const esgotado = erradas >= TENTATIVAS_DO_CODIGO
  const erro = erroDoCodigo(confirmar.error, erradas, faltaNumero)

  const aoConfirmar = (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault()
    if (confirmar.isPending || esgotado) return
    if (!codigoCompleto(codigo)) {
      setFaltaNumero(true)
      campo.current?.focus()
      return
    }
    setFaltaNumero(false)
    confirmar.mutate(
      { token, codigo },
      {
        onSuccess: () => {
          aoEntrar()
          void navegar(DEPOIS_DE_ENTRAR, { replace: true })
        },
        onError: (falha) => {
          if (falha.codigo === 'link_invalido') {
            aoVencer()
            return
          }
          if (falha.codigo === 'codigo_invalido') setErradas((n) => n + 1)
          campo.current?.focus()
          campo.current?.select()
        },
      },
    )
  }

  const botao = (
    <Botao
      type="submit"
      cheio={telefone}
      alto={telefone}
      className={fl.botaoDoCodigo}
      carregando={confirmar.isPending}
      textoCarregando="Conferindo"
      disabled={esgotado}
    >
      Entrar
    </Botao>
  )

  return (
    <CeuInteiro
      nomeDaPagina="Código do SMS"
      titulo="Falta um passo."
      apoio={telefone ? 'Este navegador é novo para a sua conta.' : 'Este navegador é novo para a sua conta. Por isso pedimos um código.'}
      constelacao={<ConstelacaoDoProduto />}
    >
      <FioNoCeu x={0}>
        <PassoNoCeu
          titulo={telefone ? 'Link aberto neste celular' : 'Link aberto neste computador'}
          detalhe={telefone ? 'Você pediu o link e tocou em Entrar.' : 'Você pediu o link e clicou em Entrar.'}
        />
        <TarefaNoCeu rotuloPor="codigo-titulo" fim pulsa={!erro}>
          <form ref={formulario} onSubmit={aoConfirmar} noValidate>
            <h2 id="codigo-titulo" ref={titulo} tabIndex={-1}>
              Digite o código do SMS
            </h2>
            {erro ? null : (
              <p>
                {telefone
                  ? 'Mandamos 6 números para o celular da sua conta.'
                  : 'Mandamos 6 números por SMS para o celular da sua conta. Na primeira entrada, é o número que você digitou.'}
              </p>
            )}
            <CampoDeCodigo
              ref={campo}
              grande
              rotulo="Código"
              className={erro ? fl.codigoComErro : fl.codigo}
              valor={codigo}
              aoMudar={(valor) => {
                setCodigo(valor)
                if (faltaNumero && codigoCompleto(valor)) setFaltaNumero(false)
              }}
              erro={
                erro ? (
                  <>
                    <strong>{erro.titulo}</strong>
                    {erro.oQueFazer}
                  </>
                ) : undefined
              }
              aria-describedby="codigo-prazo"
              aoLado={telefone ? undefined : botao}
            />
            {telefone ? botao : null}
            {erro ? (
              <p className={`${fl.ajuda} ${fl.prazoComErro}`} id="codigo-prazo">
                Depois de 5 tentativas erradas, ou passados 15 minutos do pedido do link, este código deixa de valer. Aí, peça outro link: recomeça pelo e-mail.
              </p>
            ) : (
              <>
                <p className={`${fl.ajuda} ${fl.prazo}`} id="codigo-prazo">
                  {telefone
                    ? 'Vence com o link, 15 minutos depois do pedido. São 5 tentativas.'
                    : 'Vence junto com o link, 15 minutos depois do pedido, e aceita 5 tentativas.'}
                </p>
                {telefone ? (
                  <p className={`${fl.ajuda} ${fl.ajudaSeguida}`}>
                    <strong>Não chegou?</strong> Peça outro link: recomeça pelo e-mail. <strong>Trocou de celular?</strong> Hoje não dá
                    para trocar sem entrar: fale com o time.
                  </p>
                ) : (
                  <p className={`${fl.ajuda} ${fl.ajudaSeguida}`}>
                    <strong>Trocou de celular?</strong> O código vai para o número da sua conta, e hoje não há como trocá-lo sem entrar.
                    Fale com o time do Sanduleak.
                  </p>
                )}
              </>
            )}
            <div className={`${fl.acoes} ${erro ? fl.acoesDoCodigoComErro : fl.acoesDoCodigo}`}>
              <LinkBotao to="/entrar" variante={erro ? 'contorno' : 'neutro'} cheio={telefone} alto={telefone}>
                Pedir outro link
              </LinkBotao>
              {telefone || erro ? null : (
                <p className={fl.lado}>
                  <strong>Não chegou?</strong> Outro link recomeça pelo e-mail. Abrir este mesmo link de novo não manda outro código.
                </p>
              )}
            </div>
          </form>
        </TarefaNoCeu>
      </FioNoCeu>
    </CeuInteiro>
  )
}

function LinkVencido({ depoisDeUmPasso }: { depoisDeUmPasso: boolean }) {
  const telefone = useArranjo() === 'telefone'
  const titulo = useRef<HTMLHeadingElement | null>(null)

  // Vindo do clique ou do código, o foco acompanha a mudança; abrindo a página já assim, o leitor começa do alto.
  useEffect(() => {
    if (depoisDeUmPasso) titulo.current?.focus()
  }, [depoisDeUmPasso])
  return (
    <CeuInteiro nomeDaPagina="Link de entrada vencido" titulo="Você abriu o link de entrada." constelacao={<ConstelacaoDoProduto />}>
      <FioNoCeu x={0}>
        <PassoNoCeu titulo="Link pedido" detalhe="Chegou no seu e-mail." />
        <TarefaNoCeu rotuloPor="vencido-titulo" pulsa={false}>
          <h2 id="vencido-titulo" ref={titulo} tabIndex={-1}>
            Este link não vale mais
          </h2>
          <p>Ele passou dos 15 minutos, já foi usado ou chegou incompleto. Peça outro.</p>
          <div className={fl.acoes}>
            <LinkBotao to="/entrar" cheio={telefone} alto={telefone}>
              Pedir outro link
            </LinkBotao>
          </div>
          <p className={fl.ajuda}>Qualquer link pedido nos últimos 15 minutos e ainda não usado serve.</p>
        </TarefaNoCeu>
        <PassoNoCeu futuro fim titulo="Digitar o código do SMS" detalhe="Só na primeira vez neste navegador." />
      </FioNoCeu>
    </CeuInteiro>
  )
}
