// /criancas: escolher a criança (maquetes/60-entrar.html, criancas-c, criancas-muitas-c, criancas-t, uma-c, uma-t
// e uma-escola-c). A lista no fio, decisão do Arthur em 28/11: uma pipa, um fio, cada criança um ponto, quem tem
// laudo esperando primeiro (a ordem vem pronta de useCriancas). Quem tem uma criança só vai direto para ela; quem
// não tem nenhuma vê o começo certo para o tipo de conta. A Guarda já cuidou do carregando, da falha e do 401.
import { useRef, useState, type KeyboardEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'
import type { CriancaDaLista, Eu } from '../../api/modelos.ts'
import { useAlturaDaJanela, useArranjo } from '../../estilo/arranjo.ts'
import { useFocoAoAbrir } from '../../moldura/foco.ts'
import { casaDaCrianca, ehContaDeFamilia } from '../../moldura/permissoes.ts'
import { useSessao } from '../../moldura/Sessao.tsx'
import { Campo, CeuInteiro, ConstelacaoNoCeu, CriancaNoFio, Fio, FioItem, FioNoCeu, LinkBotao, PassoNoCeu, SoLeitor, TarefaNoCeu } from '../../ui/index.ts'
import fl from '../entrar/folha.module.css'
import css from './criancas.module.css'
import { CABEM_NA_TELA, cabemNaJanela, comecoDaConta, criancasComCasa, filtrarPeloNome, papelNaLista, textoDaPendencia } from './regras.ts'

export default function Criancas() {
  const { eu, criancas } = useSessao()
  // A mesma conta da Guarda: a lista nunca leva a uma tela de onde a Guarda mandaria de volta para cá.
  const contaDeFamilia = ehContaDeFamilia(eu.tipoDeConta, criancas)
  const lista = criancasComCasa(criancas, contaDeFamilia)
  const unica = lista.length === 1 && lista[0] ? casaDaCrianca(lista[0], contaDeFamilia) : null
  if (unica) return <Navigate to={unica} replace />
  if (lista.length === 0) return <SemCrianca eu={eu} />
  return <ListaNoFio eu={eu} lista={lista} contaDeFamilia={contaDeFamilia} />
}

function SairDoAlto() {
  return <Link to="/sair">Sair</Link>
}

function ListaNoFio({ eu, lista, contaDeFamilia }: { eu: Eu; lista: CriancaDaLista[]; contaDeFamilia: boolean }) {
  const telefone = useArranjo() === 'telefone'
  const altura = useAlturaDaJanela()
  const navegar = useNavigate()
  // No computador conta o que cabe na janela de agora: numa janela baixa o alto fica preso mais cedo, e só a lista rola.
  const muitas = lista.length > (telefone ? CABEM_NA_TELA : cabemNaJanela(altura))
  const [busca, setBusca] = useState('')
  const [rolada, setRolada] = useState(false)
  const filtrada = filtrarPeloNome(lista, busca)
  const campoDaBusca = useRef<HTMLInputElement | null>(null)
  // No computador, a busca já abre com o foco: a médica digita "ben" sem procurar o campo.
  useFocoAoAbrir(campoDaBusca, muitas)
  const casa = (c: CriancaDaLista) => casaDaCrianca(c, contaDeFamilia) ?? '/criancas'
  // Enter na busca abre a primeira criança da lista filtrada: "ben" e Enter, sem rolar a lista.
  const abrirAPrimeira = (evento: KeyboardEvent<HTMLInputElement>) => {
    const primeira = filtrada[0]
    if (evento.key !== 'Enter' || !primeira || busca.trim() === '') return
    evento.preventDefault()
    void navegar(casa(primeira))
  }
  // O ponto aceso é o primeiro da fila de quem tem laudo esperando; sem pendência, nenhum pede atenção.
  const daVez = lista[0] && (lista[0].laudosAConferir ?? 0) > 0 ? lista[0].id : null

  const itens = filtrada.map((c, i) => (
    <CriancaNoFio
      key={c.id}
      nome={c.nome}
      para={casa(c)}
      pendencia={textoDaPendencia(c.laudosAConferir)}
      papel={papelNaLista(c)}
      aceso={c.id === daVez}
      fim={i === filtrada.length - 1}
      className={css.linha}
    />
  ))
  const vazio = (
    <FioItem key="nenhuma" estado="futuro" fim py={12} className={css.linha}>
      <span className={css.nenhuma}>Nenhuma criança com esse nome.</span>
    </FioItem>
  )
  const listaNoFio = (
    <Fio
      x={0}
      entre={0}
      py={telefone ? 21 : 27}
      recebeAEntrada={!muitas}
      id="lista-de-criancas"
      aria-label="Crianças"
      className={`escuro ${css.lista}`}
    >
      {itens.length > 0 ? itens : vazio}
    </Fio>
  )
  const nota = <p className={css.nota}>Falta uma criança? O acesso a cada histórico vem da família.</p>

  return (
    <CeuInteiro
      nomeDaPagina="Escolha a criança"
      titulo="Escolha a criança"
      apoio={`Você acompanha ${lista.length} crianças. Quem tem laudo esperando por você vem primeiro.`}
      emFoco
      presa={muitas}
      direita={
        <>
          {eu.nome && !telefone ? <span>{eu.nome}</span> : null}
          <SairDoAlto />
        </>
      }
      noAlto={
        muitas ? (
          <>
            <Campo
              ref={campoDaBusca}
              rotulo="Procurar pelo nome"
              type="search"
              autoComplete="off"
              spellCheck={false}
              enterKeyHint="go"
              aria-controls="lista-de-criancas"
              valor={busca}
              aoMudar={setBusca}
              onKeyDown={abrirAPrimeira}
              largura={400}
              className={css.procurar}
            />
            <SoLeitor role="status">{busca.trim() ? `${filtrada.length} de ${lista.length} crianças com esse nome.` : ''}</SoLeitor>
          </>
        ) : null
      }
    >
      {muitas ? (
        <>
          {/* O fio de entrada chega aqui, no alto da lista, e fica parado enquanto a lista rola embaixo */}
          <Fio x={0} como="div" aria-hidden="true" className={css.ancora} />
          {rolada ? <span className={css.linhaFina} aria-hidden="true" /> : null}
          <div className={css.rola} onScroll={(evento) => setRolada(evento.currentTarget.scrollTop > 0)}>
            {listaNoFio}
            {nota}
          </div>
        </>
      ) : (
        <>
          {listaNoFio}
          {nota}
        </>
      )}
    </CeuInteiro>
  )
}

/** Conta sem nenhuma criança: a família cria o histórico; profissional e escola entram pelo convite da família. */
function SemCrianca({ eu }: { eu: Eu }) {
  const telefone = useArranjo() === 'telefone'
  const comeco = comecoDaConta(eu.tipoDeConta)
  const quemUsa = eu.nome ?? (comeco === 'familia' ? 'Conta de família' : null)
  const direita = (
    <>
      {quemUsa && !telefone ? <span>{quemUsa}</span> : null}
      <SairDoAlto />
    </>
  )

  if (comeco === 'familia') {
    return (
      <CeuInteiro
        nomeDaPagina="Criar o histórico"
        titulo={telefone ? 'Esta conta ainda não tem criança.' : 'Esta conta ainda não tem nenhuma criança.'}
        apoio={telefone ? undefined : 'O histórico de cada criança começa pela família.'}
        emFoco
        direita={direita}
        constelacao={
          <ConstelacaoNoCeu
            rotulo="Quem cuida de cada criança"
            estrelas={{ familia: 'apagada', saude: 'apagada', escola: 'apagada' }}
            quem={{ familia: 'você cria o histórico', saude: 'entra por convite', escola: 'entra por convite' }}
          />
        }
      >
        <FioNoCeu x={0}>
          <TarefaNoCeu rotuloPor="comeco-titulo">
            <h2 id="comeco-titulo">Crie o histórico da criança</h2>
            <p>
              {telefone
                ? 'Tenha à mão o nome e a data de nascimento da criança, a certidão dela e um documento seu.'
                : 'Tenha à mão o nome completo e a data de nascimento da criança, um documento dela com o nome dos pais e um documento seu.'}
            </p>
            <p>
              <strong>{telefone ? 'Nesta prova, só documentos fictícios.' : 'Nesta prova de conceito, use só documentos fictícios.'}</strong>
            </p>
            <div className={fl.acoes}>
              <LinkBotao to="/criar" cheio={telefone} alto={telefone}>
                Criar o histórico
              </LinkBotao>
            </div>
          </TarefaNoCeu>
          <PassoNoCeu
            futuro
            titulo="O time confere o vínculo"
            detalhe={telefone ? 'Avisamos por e-mail quando o time decidir.' : 'Sem prazo definido. Avisamos por e-mail quando o time decidir.'}
          />
          <PassoNoCeu futuro fim titulo="O histórico abre" detalhe="Você envia documentos e acompanha a linha do tempo." />
        </FioNoCeu>
      </CeuInteiro>
    )
  }

  return (
    <CeuInteiro
      nomeDaPagina="Sem criança"
      titulo="Esta conta não tem nenhuma criança agora."
      apoio="O acesso a cada criança vem da família."
      emFoco
      direita={direita}
      constelacao={
        <ConstelacaoNoCeu
          rotulo="Quem cuida de cada criança"
          estrelas={{ familia: 'apagada', saude: 'apagada', escola: 'apagada' }}
          quem={{
            familia: 'manda o convite',
            saude: comeco === 'saude' ? 'você, por convite' : 'entra por convite',
            escola: comeco === 'escola' ? 'você, por convite' : 'entra por convite',
          }}
        />
      }
    >
      <FioNoCeu x={0}>
        <TarefaNoCeu rotuloPor="convite-titulo">
          <h2 id="convite-titulo">Você entra pelo convite da família</h2>
          <p>A família manda o convite com link para o seu e-mail ou celular. Ele vale 7&nbsp;dias. Ao abrir o link, a criança aparece na sua lista.</p>
          <p>Se a família encerrou o acesso, só ela pode convidar de novo.</p>
        </TarefaNoCeu>
        <PassoNoCeu futuro fim titulo="Abrir o link do convite" detalhe="Neste navegador, com esta conta aberta." />
      </FioNoCeu>
    </CeuInteiro>
  )
}
