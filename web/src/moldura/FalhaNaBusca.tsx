// A busca de uma tela da criança falhou: o fio desce até um ponto vazado e a folha diz o que houve e o que fazer,
// sem cor de erro (maquetes/30-linha-do-tempo.html, erro-c). "Tentar de novo" é o único botão principal. Na escola,
// o texto nunca fala de laudo, exame, valor nem do leitor (src/textos/erros.ts).
import { useId, type ReactNode } from 'react'
import { ehErroDaApi } from '../api/erros.ts'
import { useArranjo } from '../estilo/arranjo.ts'
import { ACOES } from '../textos/comuns.ts'
import { NAO_ENCONTRADO, textoDoErro } from '../textos/erros.ts'
import { Botao, Fio, FioItem, Folha, LinkBotao } from '../ui/index.ts'
import css from './falhaNaBusca.module.css'
import { useCriancaDaRota } from './Sessao.tsx'
import { useFioDaCasa } from './topoDaCasa.ts'

export interface PropsDaFolhaDaFalha {
  /** O que não veio ("Não deu para buscar a linha do tempo"). */
  titulo: string
  /** h3 quando a tela já tem o h2 acima do fio. Padrão h2. */
  nivel?: 'h2' | 'h3'
  erro: unknown
  /**
   * Uma frase depois do que houve ("O histórico de Benício continua guardado."). Com ela, o que fazer fica ao lado
   * do botão; sem ela, vai na mesma frase.
   */
  contexto?: string
  aoTentarDeNovo: () => void
  tentando?: boolean
  /** "Não encontrado" (acesso encerrado ou endereço errado) leva à lista de crianças, sem dizer qual dos dois. */
  naoEncontradoLevaAsCriancas?: boolean
  className?: string
}

/** A folha da falha, para a tela que já desenha o próprio fio (a linha do tempo). */
export function FolhaDaFalha({
  titulo,
  nivel: Titulo = 'h2',
  erro,
  contexto,
  aoTentarDeNovo,
  tentando,
  naoEncontradoLevaAsCriancas,
  className,
}: PropsDaFolhaDaFalha) {
  const id = useId()
  const { perfil } = useCriancaDaRota()
  const naoEncontrado = naoEncontradoLevaAsCriancas === true && ehErroDaApi(erro) && erro.tipo === 'nao_encontrado'
  const texto = textoDoErro(erro, perfil?.papel === 'escola' ? 'escola' : 'todos')
  return (
    <Folha como="section" className={[css.folha, className].filter(Boolean).join(' ')} aria-labelledby={id}>
      {/* O leitor de tela ouve a falha inteira na hora: o que não veio e o que houve. */}
      <div role="alert">
        <Titulo id={id} className={css.titulo}>
          {naoEncontrado ? NAO_ENCONTRADO.titulo : titulo}
        </Titulo>
        <p className={css.texto}>
          {naoEncontrado ? NAO_ENCONTRADO.oQueFazer : `${texto.titulo}. ${contexto ?? texto.oQueFazer}`}
        </p>
      </div>
      <div className={css.acoes}>
        {naoEncontrado ? (
          <LinkBotao to="/criancas">{ACOES.irParaAsCriancas}</LinkBotao>
        ) : (
          <>
            <Botao onClick={aoTentarDeNovo} carregando={tentando} textoCarregando="Buscando">
              {ACOES.tentarDeNovo}
            </Botao>
            {contexto ? <p className={css.meta}>{texto.oQueFazer}</p> : null}
          </>
        )}
      </div>
    </Folha>
  )
}

export interface PropsDaFalhaNaBusca extends PropsDaFolhaDaFalha {
  /** O que fica acima do fio: o cabeçalho da tela. */
  cabecalho?: ReactNode
  /** A tela inteira da falha (o espaço acima do fio, quando não há cabeçalho). */
  classeDaTela?: string
  classeDoFio?: string
}

/** A tela da falha: o fio da casa desce reto até a folha (Exames, o gráfico, a tela da escola). */
export function FalhaNaBusca({ cabecalho, classeDaTela, classeDoFio, ...folha }: PropsDaFalhaNaBusca) {
  const { x, recuo } = useFioDaCasa()
  const telefone = useArranjo() === 'telefone'
  return (
    <div className={classeDaTela}>
      {cabecalho}
      <Fio x={x} className={classeDoFio}>
        <FioItem estado="futuro" fim py={telefone ? 30 : 38} style={{ paddingLeft: recuo, paddingRight: telefone ? 16 : 40 }}>
          <FolhaDaFalha {...folha} />
        </FioItem>
      </Fio>
    </div>
  )
}
