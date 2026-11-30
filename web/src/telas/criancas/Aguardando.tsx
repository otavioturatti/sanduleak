// /aguardando/:childId: o vínculo da família com o histórico que ela criou (maquetes/60-entrar.html, aguardando-c,
// aguardando-t, aprovado-c, aprovado-t, recusado-c e recusado-t). Enquanto espera, toda rota da criança responde
// 404: o histórico não abre nem recebe documento. O time avisa a decisão por e-mail. A estrela da família acende
// quando o vínculo é aprovado. O motivo de uma recusa fica só com o time (DecidirItem.cs).
import { Link } from 'react-router'
import type { CriancaDaLista } from '../../api/modelos.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { NaoEncontrado } from '../../moldura/NaoEncontrado.tsx'
import { useCriancaDaRota } from '../../moldura/Sessao.tsx'
import { CeuInteiro, ConstelacaoNoCeu, FioNoCeu, LinkBotao, PassoNoCeu, TarefaNoCeu } from '../../ui/index.ts'
import fl from '../entrar/folha.module.css'
import { estadoDoVinculo } from './regras.ts'
import { primeiroNomeDe } from '../../dominio/formatar.ts'

export default function Aguardando() {
  const { crianca } = useCriancaDaRota()
  // A Guarda já mostra "não encontramos" para criança fora da lista; aqui é só para o tipo.
  if (!crianca) return <NaoEncontrado />
  const estado = estadoDoVinculo(crianca)
  if (estado === 'aprovado') return <Aprovado crianca={crianca} />
  if (estado === 'recusado') return <Recusado crianca={crianca} />
  return <Pendente crianca={crianca} />
}

function PedidoEnviado({ telefone }: { telefone: boolean }) {
  return (
    <PassoNoCeu
      titulo="Pedido enviado"
      detalhe={telefone ? 'Com os dois documentos.' : 'Com o nome, a data de nascimento e os dois documentos.'}
    />
  )
}

const sairNoAlto = <Link to="/sair">Sair</Link>

function Pendente({ crianca }: { crianca: CriancaDaLista }) {
  const telefone = useArranjo() === 'telefone'
  return (
    <CeuInteiro
      nomeDaPagina="Aguardando o time"
      arranjo="espera"
      emFoco
      titulo={crianca.nome}
      apoio={telefone ? 'Pedido enviado por você.' : 'Pedido enviado por você. O histórico abre quando o time aprovar o vínculo.'}
      direita={sairNoAlto}
      constelacao={
        <ConstelacaoNoCeu
          rotulo={`Quem cuida de ${crianca.nome}`}
          estrelas={{ familia: 'apagada', saude: 'apagada', escola: 'apagada' }}
          quem={{ familia: 'aguardando o time', saude: 'por convite, depois', escola: 'por convite, depois' }}
        />
      }
    >
      <FioNoCeu x={0}>
        <PedidoEnviado telefone={telefone} />
        <TarefaNoCeu rotuloPor="vinculo-titulo">
          <h2 id="vinculo-titulo">O time está conferindo o vínculo</h2>
          <p>
            {telefone
              ? 'Uma pessoa do time confere os documentos. Não há prazo definido.'
              : 'Uma pessoa do time confere se os documentos mostram que você é responsável pela criança. Não há prazo definido.'}
          </p>
          <ul className={fl.listaFina}>
            <li>{telefone ? 'Até a decisão, o histórico não abre.' : 'Até a decisão, o histórico não abre e não recebe documentos.'}</li>
            <li>
              <b>Avisamos por e-mail quando o time decidir.</b>{' '}
              {telefone
                ? 'Neste celular, a entrada dura até 30 dias.'
                : 'Neste computador, a entrada dura até 30 dias: o Sanduleak abre sem pedir link.'}
            </li>
            {telefone ? null : <li>Os documentos do vínculo são apagados depois da decisão.</li>}
          </ul>
          <div className={fl.acoes}>
            <LinkBotao to="/criar" variante="contorno" alto={telefone}>
              Criar o histórico de outra criança
            </LinkBotao>
          </div>
        </TarefaNoCeu>
        <PassoNoCeu futuro fim titulo="O histórico abre" detalhe="Você envia documentos e acompanha a linha do tempo." />
      </FioNoCeu>
    </CeuInteiro>
  )
}

function Aprovado({ crianca }: { crianca: CriancaDaLista }) {
  const telefone = useArranjo() === 'telefone'
  return (
    <CeuInteiro
      nomeDaPagina="Vínculo aprovado"
      arranjo="espera"
      emFoco
      titulo={crianca.nome}
      apoio={telefone ? 'Vínculo aprovado pelo time.' : 'O time aprovou o vínculo. O histórico está aberto.'}
      direita={
        <>
          {telefone ? null : <span>Conta de família</span>}
          {sairNoAlto}
        </>
      }
      constelacao={
        <ConstelacaoNoCeu
          rotulo={`Quem cuida de ${crianca.nome}`}
          estrelas={{ familia: 'acesa', saude: 'apagada', escola: 'apagada' }}
          quem={{ familia: 'você, responsável', saude: 'por convite', escola: 'por convite' }}
        />
      }
    >
      <FioNoCeu x={0}>
        <PedidoEnviado telefone={telefone} />
        <PassoNoCeu titulo="O time aprovou o vínculo" detalhe="Uma pessoa do time conferiu os documentos. Avisamos por e-mail." />
        <TarefaNoCeu rotuloPor="aberto-titulo" fim>
          <h2 id="aberto-titulo">O histórico está aberto</h2>
          <p>
            Agora você envia documentos e acompanha a linha do tempo de {primeiroNomeDe(crianca.nome)}. Comece por um laudo ou relatório que você já
            tem.
          </p>
          <div className={fl.acoes}>
            <LinkBotao to={`/c/${crianca.id}`} cheio={telefone} alto={telefone}>
              Abrir a linha do tempo
            </LinkBotao>
            {telefone ? null : <p className={fl.lado}>Nas próximas vezes, o Sanduleak abre direto na linha do tempo.</p>}
          </div>
          {telefone ? <p className={fl.ajuda}>Nas próximas vezes, o Sanduleak abre direto na linha do tempo.</p> : null}
        </TarefaNoCeu>
      </FioNoCeu>
    </CeuInteiro>
  )
}

function Recusado({ crianca }: { crianca: CriancaDaLista }) {
  const telefone = useArranjo() === 'telefone'
  return (
    <CeuInteiro
      nomeDaPagina="Vínculo não aprovado"
      arranjo="espera"
      emFoco
      titulo={crianca.nome}
      apoio={telefone ? 'O time já decidiu o vínculo.' : 'Pedido enviado por você. O time já decidiu o vínculo.'}
      direita={sairNoAlto}
      constelacao={
        <ConstelacaoNoCeu
          rotulo={`Quem cuida de ${crianca.nome}`}
          estrelas={{ familia: 'apagada', saude: 'apagada', escola: 'apagada' }}
          quem={{ familia: 'vínculo não aprovado', saude: 'ninguém ainda', escola: 'ninguém ainda' }}
        />
      }
    >
      <FioNoCeu x={0}>
        <PedidoEnviado telefone={telefone} />
        <PassoNoCeu
          titulo="O time conferiu o vínculo"
          detalhe={telefone ? 'Avisamos por e-mail.' : 'Uma pessoa do time olhou os documentos. Avisamos por e-mail.'}
        />
        <TarefaNoCeu rotuloPor="recusado-titulo" fim pulsa={false}>
          <h2 id="recusado-titulo">O vínculo não foi aprovado</h2>
          <p>
            {telefone
              ? 'O time não aprovou o pedido de vínculo. Por isso, este histórico não abre.'
              : 'O time não aprovou o pedido de vínculo com este histórico. Por isso, ele não abre.'}
          </p>
          <p>
            {telefone
              ? 'Os documentos enviados são apagados. Um pedido novo cria outro histórico, com outros documentos; este fica na sua lista como não aprovado.'
              : 'Os documentos enviados são apagados depois da decisão. Um pedido novo cria outro histórico, com outros documentos; este continua na sua lista como não aprovado.'}
          </p>
          <div className={fl.acoes}>
            <LinkBotao to="/criar" cheio={telefone} alto={telefone}>
              Fazer um pedido novo
            </LinkBotao>
          </div>
        </TarefaNoCeu>
      </FioNoCeu>
    </CeuInteiro>
  )
}
