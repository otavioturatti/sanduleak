import { Link } from 'react-router'
import { useEuSeHouver } from '../api/consultas.ts'
import { useArranjo } from '../estilo/arranjo.ts'
import { ACOES } from '../textos/comuns.ts'
import { NAO_ENCONTRADO } from '../textos/erros.ts'
import { CeuInteiro, FioNoCeu, ItemNoCeu, LinkBotao } from '../ui/index.ts'
import css from './moldura.module.css'
import { SaidaPorFaltaDeUso } from './SaidaPorFaltaDeUso.tsx'
import { useSessaoSeHouver } from './Sessao.tsx'

/**
 * "Não encontramos": endereço errado, ou uma página que não é para esta conta. Nunca diz qual dos dois, para não
 * contar que uma criança existe. Com a conta aberta, o alto mostra quem usa e "Sair", como na lista de crianças.
 */
export function NaoEncontrado() {
  // Dentro da Guarda a sessão já diz quem usa; no endereço errado, pergunta ao back sem levar ninguém a /entrar.
  const sessao = useSessaoSeHouver()
  const deFora = useEuSeHouver(sessao === null)
  const eu = sessao?.eu ?? deFora
  const telefone = useArranjo() === 'telefone'
  const direita = eu ? (
    <>
      {eu.nome && !telefone ? <span>{eu.nome}</span> : null}
      <Link to="/sair">{ACOES.sair}</Link>
    </>
  ) : undefined
  // Fora da Guarda (endereço que não existe), a conta de escola continua saindo sozinha por falta de uso; dentro dela,
  // a Guarda já cuida disso.
  const escolaDeFora = sessao === null && (deFora?.tipoDeConta === 'escola' || deFora?.tipoDeConta === 'instrutor')
  return (
    <CeuInteiro titulo={NAO_ENCONTRADO.titulo} apoio={NAO_ENCONTRADO.oQueFazer} direita={direita}>
      <FioNoCeu x={0}>
        <ItemNoCeu estado="aceso" fim py={22} className={css.acoesNoCeu}>
          <LinkBotao to="/criancas">{ACOES.irParaAsCriancas}</LinkBotao>
        </ItemNoCeu>
      </FioNoCeu>
      {escolaDeFora ? <SaidaPorFaltaDeUso primeiroNome={null} /> : null}
    </CeuInteiro>
  )
}

export default NaoEncontrado
