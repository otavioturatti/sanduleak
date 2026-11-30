// A família escreve o cartão "Sobre a criança" (maquetes/30-linha-do-tempo.html, sobre-editar-c e sobre-editar-t).
// O back guarda um texto livre só (1 a 4000 caracteres). O campo começa com o texto que já existe ou com um modelo de
// linhas sugeridas, que a família completa ou apaga. No computador, à esquerda, como o cartão vai ficar: cada linha
// "Título: texto" com o título em cima, linha com título e sem texto não aparece, nada é inferido.
// Guardar cria uma versão nova; a anterior fica guardada. Só o responsável chega aqui (a rota exige editarSobre).
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router'
import { useGravarSobre, useSobre } from '../../api/consultas.ts'
import { separarLinhas } from '../../api/adaptadores/escola.ts'
import type { CriancaDaLista } from '../../api/modelos.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import { useCriancaDaRota } from '../../moldura/Sessao.tsx'
import { useAjustarTopo, useFioDaCasa, useFioDaColuna } from '../../moldura/topoDaCasa.ts'
import { ACOES } from '../../textos/comuns.ts'
import { textoDoErro } from '../../textos/erros.ts'
import { Aviso, Botao, CampoDeTexto, contarCaracteres, Doca, Fio, FioItem, Folha } from '../../ui/index.ts'
import { CartaoSobre } from './Coluna.tsx'
import { cursorAoAbrir, type CartaoGuardado } from './regras.ts'
import css from './tarefa.module.css'
import { primeiroNomeDe } from '../../dominio/formatar.ts'

/** O limite do back para o texto do cartão. */
const LIMITE = 4000

/** As linhas sugeridas da primeira vez: a família completa ou apaga. */
const MODELO = ['Comunicação: ', 'O que acalma: ', 'Numa crise: ', 'Restrição alimentar: '].join('\n')

/** No computador, o fio da tarefa passa 36 px antes da coluna do campo (em x = 736 no quadro de 1440), como no laudo. */
const FIO_NA_COLUNA = -36

export default function EditarSobre() {
  const { crianca } = useCriancaDaRota()
  if (!crianca) return null
  return <Escrever key={crianca.id} crianca={crianca} />
}

function Escrever({ crianca }: { crianca: CriancaDaLista }) {
  const childId = crianca.id
  const telefone = useArranjo() === 'telefone'
  const { x } = useFioDaCasa()
  const sobre = useSobre(childId)
  const gravar = useGravarSobre()
  const navegar = useNavigate()
  const [escrito, setEscrito] = useState<string | null>(null)
  const [tentouVazio, setTentouVazio] = useState(false)
  const primeiroNome = primeiroNomeDe(crianca.nome)
  const { coluna: fioDaColuna, x: xDoFio } = useFioDaColuna<HTMLElement>(!telefone, FIO_NA_COLUNA)
  useAjustarTopo({ apoio: telefone ? 'Escrever o cartão' : 'Cartão "Sobre a criança"', xDoFio })

  const xDaColuna = telefone ? x : FIO_NA_COLUNA
  const texto = escrito ?? sobre.data?.texto ?? MODELO
  const linhas = separarLinhas(texto)
  const passou = contarCaracteres(texto) > LIMITE

  // No computador, o campo já abre com o cursor onde se escreve (no telefone não: o teclado cobriria a tela).
  const campoDoTexto = useRef<HTMLTextAreaElement | null>(null)
  const carregou = sobre.data !== undefined
  useEffect(() => {
    const campo = campoDoTexto.current
    if (!carregou || telefone || !campo) return
    const onde = cursorAoAbrir(campo.value)
    campo.focus()
    campo.setSelectionRange(onde, onde)
    // Só quando o cartão chega: depois, o cursor é de quem escreve (girar o telefone não puxa o foco de volta).
  }, [carregou])

  const guardar = (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault()
    if (linhas.length === 0) {
      setTentouVazio(true)
      return
    }
    if (passou || gravar.isPending) return
    // Na volta, a linha do tempo diz no cartão que ele foi guardado, e a que horas (Coluna.tsx, Guardado).
    const guardado: CartaoGuardado = { cartaoGuardado: new Date().toISOString() }
    gravar.mutate(
      { childId, conteudo: texto.trim() },
      { onSuccess: () => void navegar(`/c/${childId}`, { replace: true, state: guardado }) },
    )
  }

  // Ctrl+Enter (Cmd+Enter no Mac) guarda: no texto longo, o Enter sozinho é a linha nova.
  const atalhoDeGuardar = (evento: KeyboardEvent<HTMLTextAreaElement>) => {
    if (evento.key !== 'Enter' || !(evento.ctrlKey || evento.metaKey)) return
    evento.preventDefault()
    evento.currentTarget.form?.requestSubmit()
  }

  if (!sobre.data) {
    const falha = sobre.isError ? textoDoErro(sobre.error) : null
    return (
      <div className={css.tarefa}>
        <div className={telefone ? css.fioNoTelefone : css.colunaDoCartao}>
          <Fio x={xDaColuna} ref={fioDaColuna}>
            {falha ? (
              <FioItem estado="futuro" fim py={telefone ? 30 : 38} className={css.item}>
                <Folha como="section" className={css.falha} aria-labelledby="cartao-falha">
                  <h2 id="cartao-falha">Não deu para abrir o cartão</h2>
                  <p>
                    {falha.titulo}. {falha.oQueFazer}
                  </p>
                  <div className={css.acoesDaFalha}>
                    <Botao onClick={() => void sobre.refetch()}>{ACOES.tentarDeNovo}</Botao>
                  </div>
                </Folha>
              </FioItem>
            ) : (
              <FioItem estado="aceso" fim py={12} className={css.item}>
                <p className={css.buscando} role="status">
                  Buscando o cartão
                </p>
              </FioItem>
            )}
          </Fio>
        </div>
      </div>
    )
  }

  const erroDoCampo = tentouVazio && linhas.length === 0 ? 'Escreva pelo menos uma linha com texto depois do título.' : undefined
  const falhaAoGuardar = gravar.isError ? textoDoErro(gravar.error) : null
  const ajuda = telefone
    ? 'As linhas do modelo são sugestão: complete ou apague. Cada linha "Título: texto" aparece com o título em cima.'
    : 'As linhas do modelo são sugestão: complete, apague ou escreva do seu jeito. Cada linha "Título: texto" aparece no cartão com o título em cima; linha com título e sem texto não aparece.'
  const campo = (
    <CampoDeTexto
      ref={campoDoTexto}
      onKeyDown={atalhoDeGuardar}
      rotulo={telefone ? `O que ajuda a cuidar de ${primeiroNome}` : 'Texto do cartão'}
      valor={texto}
      aoMudar={(novo) => {
        setEscrito(novo)
        setTentouVazio(false)
      }}
      limite={LIMITE}
      ajuda={ajuda}
      erro={erroDoCampo}
    />
  )
  const avisoDeFalha = falhaAoGuardar ? (
    <Aviso tom="falha" titulo={`${falhaAoGuardar.titulo}. O cartão não foi guardado.`}>
      {falhaAoGuardar.oQueFazer} O que você escreveu continua aqui.
    </Aviso>
  ) : null

  if (telefone) {
    return (
      <form className={css.tarefa} onSubmit={guardar} noValidate>
        {/* O fio segue até a doca (a moldura recorta o que passa do pé) */}
        <Fio x={xDaColuna} entre={14} continua className={css.fioNoTelefone}>
          <FioItem estado="aceso" py={26} className={css.item}>
            <Folha como="div" nova className={css.escrever}>
              <h2>Sobre a criança</h2>
              <p>Todos que têm acesso a {primeiroNome} leem este cartão, inclusive a escola.</p>
              {campo}
              {avisoDeFalha}
            </Folha>
          </FioItem>
        </Fio>
        <Doca tom="claro" ponto="normal">
          <Botao type="submit" cheio alto carregando={gravar.isPending} textoCarregando="Guardando">
            Guardar
          </Botao>
        </Doca>
      </form>
    )
  }

  return (
    <div className={css.tarefa}>
      <section className={css.previa} aria-labelledby="cartao-previa">
        <h2 id="cartao-previa" className={css.previaTitulo}>
          Como fica no cartão
        </h2>
        <CartaoSobre
          linhas={linhas}
          escritoEm={null}
          nivel="h3"
          className={css.previaCartao}
          vazio={<p className={css.previaVazia}>Nada escrito ainda. Cada linha com texto aparece aqui.</p>}
        />
      </section>
      <form className={css.colunaDoCartao} onSubmit={guardar} noValidate>
        <h2>O que ajuda a cuidar de {primeiroNome}</h2>
        <p>Todos que têm acesso a {primeiroNome} leem este cartão, inclusive a escola.</p>
        <Fio x={xDaColuna} py={32} entre={16} style={{ marginTop: 20 }} ref={fioDaColuna}>
          <FioItem estado="aceso">
            <Folha como="div" nova className={css.escrever}>
              {campo}
            </Folha>
          </FioItem>
          <FioItem fim py={22} antes={20} className={css.guardar}>
            <Botao type="submit" carregando={gravar.isPending} textoCarregando="Guardando">
              Guardar
            </Botao>
            <span>A versão anterior fica guardada.</span>
            {avisoDeFalha}
          </FioItem>
        </Fio>
      </form>
    </div>
  )
}
