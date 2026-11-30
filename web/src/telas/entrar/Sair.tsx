// /sair: sair neste navegador (maquetes/60-entrar.html, sair-c). Chega-se por "Sair" na conta, no alto de toda
// tela com criança (no telefone, pela folha "Conta"), e pelas telas de céu inteiro. "Voltar" leva à tela de onde a
// pessoa veio; "Sair" derruba só a sessão deste navegador (Sair.cs:15-31). O navegador continua reconhecido: a
// próxima entrada nele não pede código. Não há "sair de todos" nem "esquecer este computador".
import { useQueryClient } from '@tanstack/react-query'
import { useLocation, useNavigate } from 'react-router'
import { useSair } from '../../api/consultas.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { encerrarNaAba, SAIDA_DA_SESSAO } from '../../moldura/fimDaSessao.ts'
import { useSessao } from '../../moldura/Sessao.tsx'
import { avisarOutrasAbas } from '../../sessao/entreAbas.ts'
import { Botao, CeuInteiro, ConstelacaoNoCeu, FioNoCeu, TarefaNoCeu } from '../../ui/index.ts'
import { FalhaNaFolha } from './Entrar.tsx'
import fl from './folha.module.css'
import { grupoDaConta } from './regras.ts'

export default function Sair() {
  const telefone = useArranjo() === 'telefone'
  const { eu } = useSessao()
  const sair = useSair()
  const consultas = useQueryClient()
  const navegar = useNavigate()
  const local = useLocation()
  const aparelho = telefone ? 'celular' : 'computador'
  const meu = grupoDaConta(eu.tipoDeConta)

  // Pela promessa, e não pelo retorno do `mutate`: apagar a memória pode desmontar esta tela antes do retorno. Com a
  // sessão fechada no back, nada da conta fica nesta aba nem nas outras. A falha aparece na folha (sair.error).
  const aoSair = () => {
    if (sair.isPending) return
    void sair.mutateAsync().then(
      () => {
        encerrarNaAba('sair', consultas)
        avisarOutrasAbas('saiu')
        void navegar('/entrar', { replace: true, state: SAIDA_DA_SESSAO })
      },
      () => undefined,
    )
  }

  // A chave "default" é a da primeira página aberta nesta aba: aí não há tela de onde voltar dentro do aplicativo.
  const voltar = () => {
    if (local.key !== 'default') void navegar(-1)
    else void navegar('/criancas')
  }

  return (
    <CeuInteiro
      nomeDaPagina="Sair"
      titulo={`Sair neste ${aparelho}?`}
      direita={eu.nome && !telefone ? <span>{eu.nome}</span> : null}
      constelacao={
        <ConstelacaoNoCeu
          rotulo="Quem cuida da criança"
          estrelas={{
            familia: meu === 'familia' ? 'acesa' : 'presente',
            saude: meu === 'saude' ? 'acesa' : 'presente',
            escola: meu === 'escola' ? 'acesa' : 'presente',
          }}
          quem={{
            familia: meu === 'familia' ? 'você' : '',
            saude: meu === 'saude' ? 'você' : '',
            escola: meu === 'escola' ? 'você' : '',
          }}
        />
      }
    >
      <FioNoCeu x={0}>
        <TarefaNoCeu rotuloPor="sair-titulo" fim>
          <h2 id="sair-titulo">A sessão termina só aqui</h2>
          <p>Nos outros aparelhos em que você entrou, ela continua aberta. Para voltar a este {aparelho}, peça um link de entrada.</p>
          <p>
            <strong>Este {aparelho} continua reconhecido:</strong> na próxima entrada aqui, basta o link do e-mail, sem o código do SMS. Por
            enquanto, não há como fazer o Sanduleak esquecer este {aparelho}.
          </p>
          {sair.error ? <FalhaNaFolha erro={sair.error} onde="pedido" /> : null}
          <div className={fl.acoes}>
            <Botao cheio={telefone} alto={telefone} carregando={sair.isPending} textoCarregando="Saindo" onClick={aoSair}>
              Sair
            </Botao>
            <Botao variante="neutro" cheio={telefone} alto={telefone} onClick={voltar}>
              Voltar
            </Botao>
          </div>
        </TarefaNoCeu>
      </FioNoCeu>
    </CeuInteiro>
  )
}
