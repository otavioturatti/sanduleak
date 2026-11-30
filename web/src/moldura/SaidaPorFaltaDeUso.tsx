import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router'
import { useSair } from '../api/consultas.ts'
import { ehErroDaApi } from '../api/erros.ts'
import { avisarOutrasAbas } from '../sessao/entreAbas.ts'
import { SAIDA_POR_FALTA_DE_USO } from '../textos/sessao.ts'
import { Botao, Dialogo } from '../ui/index.ts'
import { encerrarNaAba, marcarSaidaPendente, SAIDA_DA_SESSAO, useHaTextoNaoGuardado } from './fimDaSessao.ts'
import css from './moldura.module.css'
import { useRelogioDeUso, type AmbienteDoRelogio } from './relogioDeUso.ts'

export interface PropsDaSaidaPorFaltaDeUso {
  /** O primeiro nome da criança aberta ("a página de Benício"). Nulo fora da casa de uma criança (a lista, sair). */
  primeiroNome: string | null
  /** Só para teste: o relógio e o armazenamento falsos. */
  ambiente?: AmbienteDoRelogio
}

/**
 * O aviso de que a entrada vai fechar por falta de uso (maquetes/50-escola.html, inativa-c) e a saída de verdade. Vale
 * em toda tela da conta de escola: a Guarda monta este aviso uma vez, e ele fica montado entre as trocas de tela.
 * Ao fechar, o texto que não foi guardado se perde de propósito (o aviso diz antes): é a única exceção à regra de
 * nunca esvaziar o campo, para quem sentar depois no computador da escola não ler o que ficou. As outras abas fecham
 * junto (sessao/entreAbas.ts).
 */
export function SaidaPorFaltaDeUso({ primeiroNome, ambiente }: PropsDaSaidaPorFaltaDeUso) {
  const { fase, continuar } = useRelogioDeUso(true, ambiente)
  const textoNaoGuardado = useHaTextoNaoGuardado()
  const sair = useSair()
  const consultas = useQueryClient()
  const navegar = useNavigate()
  const saindo = useRef(false)

  const sairAgora = () => {
    if (saindo.current) return
    saindo.current = true
    // Primeiro some tudo desta aba e das outras; o pedido ao back vai depois, sem segurar a tela. Se ele falhar,
    // tenta mais uma vez. Falhando as duas, a sessão continua aberta no back: a tela de entrar diz isso e tenta de novo
    // quando a rede voltar. Um 401 quer dizer que a sessão já não existe: a saída valeu.
    encerrarNaAba('falta_de_uso', consultas)
    avisarOutrasAbas('saiu')
    sair
      .mutateAsync()
      .catch(() => sair.mutateAsync())
      .then(
        () => marcarSaidaPendente(false),
        (erro: unknown) => marcarSaidaPendente(!(ehErroDaApi(erro) && erro.tipo === 'sem_sessao')),
      )
    void navegar('/entrar', { replace: true, state: SAIDA_DA_SESSAO })
  }

  // O efeito roda depois da passada em que a fase virou "fechar", com a função dessa mesma passada.
  useEffect(() => {
    if (fase === 'fechar') sairAgora()
  }, [fase])

  return (
    <Dialogo
      aberto={fase === 'avisando'}
      // Esc não fecha: o aviso pede que alguém diga, com o botão, que ainda está ali.
      aoFechar={() => undefined}
      fechaNoVeu={false}
      titulo={SAIDA_POR_FALTA_DE_USO.titulo}
      acoes={
        <>
          <Botao onClick={continuar}>{SAIDA_POR_FALTA_DE_USO.continuar}</Botao>
          <Botao variante="neutro" onClick={sairAgora} carregando={sair.isPending} textoCarregando={SAIDA_POR_FALTA_DE_USO.saindo}>
            {SAIDA_POR_FALTA_DE_USO.sairAgora}
          </Botao>
        </>
      }
    >
      <p>{SAIDA_POR_FALTA_DE_USO.parada(primeiroNome)}</p>
      {textoNaoGuardado ? <p className={css.saidaTexto}>{SAIDA_POR_FALTA_DE_USO.textoNaoGuardado}</p> : null}
    </Dialogo>
  )
}
