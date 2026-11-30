// /criar: criar o histórico da criança (maquetes/60-entrar.html, criar-c e criar-t). Tudo numa tela: o nome, a
// data de nascimento e os dois documentos do vínculo. Quem confere vê só os documentos, não o nome nem a data
// digitados (FilaDoTime): o nome é declarado por quem cria. Depois do envio, o vínculo espera o time
// (/aguardando/:childId). "Voltar" leva à lista, que mostra o começo (uma-c) ou o pedido que já espera.
import { useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { useCriancas, useCriarHistorico } from '../../api/consultas.ts'
import { ehErroDaApi } from '../../api/erros.ts'
import { useArranjo, useJanelaBaixa } from '../../estilo/arranjo.ts'
import comum from '../../estilo/comum.module.css'
import { useFocoAoAbrir } from '../../moldura/foco.ts'
import { ehFalhaAmbigua } from '../../moldura/pedidos.ts'
import { useSessao } from '../../moldura/Sessao.tsx'
import { Botao, Campo, CeuInteiro, ConstelacaoNoCeu, Doca, FioNoCeu, ItemNoCeu, TarefaNoCeu } from '../../ui/index.ts'
import { FalhaNaFolha } from '../entrar/Entrar.tsx'
import fl from '../entrar/folha.module.css'
import css from './criancas.module.css'
import { ACEITA, acharHistoricoCriado, erroDoArquivo, erroDoNome, hojeIso, lerNascimento, oQueFalta, tamanhoLegivel } from './regras.ts'

interface Erros {
  nome?: string
  nascimento?: string
  certidao?: string
  documento?: string
}

const ID = {
  nome: 'criar-nome',
  nascimento: 'criar-nascimento',
  certidao: 'criar-certidao',
  documento: 'criar-documento',
} as const

export default function Criar() {
  const telefone = useArranjo() === 'telefone'
  // Na janela baixa a constelação grande desceria até a folha da criança: ela entra reduzida, como no topo grande.
  const janelaBaixa = useJanelaBaixa(820)
  const navegar = useNavigate()
  const criar = useCriarHistorico()
  const { criancas } = useSessao()
  const listaDaConta = useCriancas()
  // Um envio que falhou sem resposta clara pode ter criado o histórico: o próximo confere a lista antes de mandar.
  const semResposta = useRef<{ nome: string; antes: ReadonlySet<string> } | null>(null)
  const [conferindo, setConferindo] = useState(false)
  const [falhaAoConferir, setFalhaAoConferir] = useState<unknown>(null)
  const campoDoNome = useRef<HTMLInputElement | null>(null)
  useFocoAoAbrir(campoDoNome)
  const [nome, setNome] = useState('')
  const [nascimento, setNascimento] = useState('')
  const [certidao, setCertidao] = useState<File | null>(null)
  const [documento, setDocumento] = useState<File | null>(null)
  const [erros, setErros] = useState<Erros>({})

  const hoje = hojeIso()
  const data = lerNascimento(nascimento, hoje)
  const falta = oQueFalta({
    nome: erroDoNome(nome) === null,
    nascimento: 'iso' in data,
    documentos: (certidao ? 1 : 0) + (documento ? 1 : 0),
  })
  const criancaPronta = erroDoNome(nome) === null && 'iso' in data
  // O ponto aceso é o passo que ainda falta; com tudo preenchido, é o envio.
  const daVez: 'crianca' | 'documentos' | 'enviar' = !criancaPronta ? 'crianca' : falta ? 'documentos' : 'enviar'

  const aoMudarNascimento = (valor: string) => {
    setNascimento(valor)
    // A data completa é conferida na hora; incompleta, só no envio, para não reclamar enquanto a pessoa digita.
    const lida = lerNascimento(valor, hoje)
    setErros((antes) => ({ ...antes, nascimento: valor.length === 10 && 'erro' in lida ? lida.erro : undefined }))
  }

  const aoEscolher = (qual: 'certidao' | 'documento', arquivo: File | null) => {
    if (!arquivo) return
    const erro = erroDoArquivo(arquivo)
    ;(qual === 'certidao' ? setCertidao : setDocumento)(erro ? null : arquivo)
    setErros((antes) => ({ ...antes, [qual]: erro ?? undefined }))
  }

  const aoEnviar = (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault()
    if (criar.isPending || conferindo) return
    const novos: Erros = {
      nome: erroDoNome(nome) ?? undefined,
      nascimento: 'erro' in data ? data.erro : undefined,
      certidao: certidao ? undefined : (erros.certidao ?? 'Escolha o documento da criança.'),
      documento: documento ? undefined : (erros.documento ?? 'Escolha o seu documento.'),
    }
    setErros(novos)
    const primeiro = (['nome', 'nascimento', 'certidao', 'documento'] as const).find((campo) => novos[campo])
    if (primeiro || !certidao || !documento || !('iso' in data)) {
      if (primeiro) document.getElementById(ID[primeiro])?.focus()
      return
    }
    const dados = { nome: nome.trim(), dataNascimento: data.iso, certidao, documentoResponsavel: documento }
    const mandar = () => {
      const antes = new Set(criancas.map((c) => c.id))
      criar.mutate(dados, {
        onSuccess: ({ childId }) => void navegar(`/aguardando/${childId}`, { replace: true }),
        onError: (erro) => {
          if (ehFalhaAmbigua(erro)) semResposta.current = semResposta.current ?? { nome: dados.nome, antes }
        },
      })
    }
    setFalhaAoConferir(null)
    const anterior = semResposta.current
    if (!anterior) return mandar()
    setConferindo(true)
    void listaDaConta.refetch().then((lida) => {
      setConferindo(false)
      if (lida.error || !lida.data) return setFalhaAoConferir(lida.error)
      // Procura pelo nome do envio que falhou: se ele foi criado, é aquele, mesmo que o nome tenha sido corrigido depois.
      const criado = acharHistoricoCriado(anterior.antes, lida.data, anterior.nome)
      if (criado) return void navegar(`/aguardando/${criado}`, { replace: true })
      // Nada foi criado: pode mandar.
      semResposta.current = null
      mandar()
    })
  }

  const falhaDoEnvio = falhaAoConferir ?? criar.error

  const enviar = (
    <Botao
      type="submit"
      cheio={telefone}
      alto={telefone}
      carregando={criar.isPending || conferindo}
      textoCarregando={conferindo ? 'Conferindo' : 'Enviando'}
      disabled={telefone && falta !== null}
      className={telefone ? css.botaoDaDoca : undefined}
    >
      {telefone ? (
        <>
          Enviar para conferir
          {falta && !criar.isPending ? <span>{falta}</span> : null}
        </>
      ) : (
        'Enviar para o time conferir'
      )}
    </Botao>
  )

  return (
    <CeuInteiro
      nomeDaPagina="Criar o histórico"
      arranjo="criar"
      anda={false}
      titulo={telefone ? 'Criar o histórico' : 'Criar o histórico da criança'}
      apoio={telefone ? undefined : 'Tudo nesta tela. Depois, o time confere o vínculo e avisa você por e-mail.'}
      direita={<Link to="/criancas">Voltar</Link>}
      constelacao={
        <ConstelacaoNoCeu
          rotulo="Quem cuida da criança"
          estrelas={{ familia: 'apagada', saude: 'apagada', escola: 'apagada' }}
          quem={{ familia: 'você, ao enviar', saude: 'por convite', escola: 'por convite' }}
          reduzida={janelaBaixa}
        />
      }
    >
      <form onSubmit={aoEnviar} noValidate aria-label="Criar o histórico da criança">
        <FioNoCeu x={0} continua={telefone}>
          <TarefaNoCeu aceso={daVez === 'crianca'} rotuloPor="criar-crianca">
            <h2 id="criar-crianca">A criança</h2>
            <div className={`${fl.campos} ${css.nomeData}`}>
              <Campo
                ref={campoDoNome}
                id={ID.nome}
                rotulo="Nome completo"
                autoComplete="off"
                maxLength={200}
                valor={nome}
                aoMudar={(valor) => {
                  setNome(valor)
                  if (erros.nome) setErros((antes) => ({ ...antes, nome: undefined }))
                }}
                erro={erros.nome}
                ajuda={telefone ? undefined : 'Como está no documento da criança.'}
              />
              <Campo
                id={ID.nascimento}
                rotulo="Data de nascimento"
                mascara="data"
                largura={telefone ? 180 : undefined}
                valor={nascimento}
                aoMudar={aoMudarNascimento}
                erro={erros.nascimento}
                ajuda="Só os números: o campo põe as barras."
              />
            </div>
          </TarefaNoCeu>
          <TarefaNoCeu aceso={daVez === 'documentos'} rotuloPor="criar-documentos">
            <h2 id="criar-documentos">Documentos do vínculo</h2>
            {telefone ? (
              <p>
                <strong>Só documentos fictícios.</strong> PDF, JPG ou PNG, até 10 MB cada.
              </p>
            ) : (
              <p>Com os dois, o time confere que você é responsável pela criança. Só o time vê, e eles são apagados depois.</p>
            )}
            <div className={css.provas}>
              <Prova
                id={ID.certidao}
                rotulo="Documento da criança"
                ajuda={telefone ? 'Com o nome dos pais, como a certidão.' : 'Com o nome dos pais, como a certidão de nascimento.'}
                deQuem="do documento da criança"
                arquivo={certidao}
                erro={erros.certidao}
                aoEscolher={(arquivo) => aoEscolher('certidao', arquivo)}
              />
              <Prova
                id={ID.documento}
                rotulo="Documento seu"
                ajuda={telefone ? 'Para conferir o seu nome.' : 'Para conferir o seu nome no documento da criança.'}
                deQuem="do seu documento"
                arquivo={documento}
                erro={erros.documento}
                aoEscolher={(arquivo) => aoEscolher('documento', arquivo)}
              />
            </div>
            {telefone ? null : (
              <p className={css.formatos}>
                PDF, JPG ou PNG, até 10 MB cada. <strong>Nesta prova de conceito, envie só documentos fictícios.</strong>
              </p>
            )}
            {ehErroDaApi(falhaDoEnvio) ? <FalhaNaFolha erro={falhaDoEnvio} onde="pedido" /> : null}
            {falhaDoEnvio && ehFalhaAmbigua(falhaDoEnvio) ? (
              <p className={fl.ajuda}>Não deu para saber se o histórico foi criado. Ao enviar de novo, a tela confere antes, para não criar dois.</p>
            ) : null}
          </TarefaNoCeu>
          {telefone ? null : (
            <ItemNoCeu estado={daVez === 'enviar' ? 'aceso' : 'futuro'} fim py={22} antes={20} className={css.enviarItem}>
              {enviar}
              <span>O histórico abre quando o time aprovar. Avisamos por e-mail.</span>
            </ItemNoCeu>
          )}
        </FioNoCeu>
        {telefone ? (
          <Doca tom="claro" ponto={falta === null ? 'aceso' : 'futuro'} className={`escuro ${css.docaDoCriar} ${falta === null ? css.docaPronta : css.docaEsperando}`}>
            {enviar}
          </Doca>
        ) : null}
      </form>
    </CeuInteiro>
  )
}

interface PropsDaProva {
  id: string
  rotulo: string
  ajuda: string
  /** Para o nome do botão: "Trocar o arquivo do documento da criança". */
  deQuem: string
  arquivo: File | null
  erro?: string
  aoEscolher: (arquivo: File | null) => void
}

/**
 * Um documento do vínculo: o nome e o tamanho do arquivo escolhido, e o botão que abre o seletor do sistema.
 * O campo de arquivo do navegador fica escondido; quem recebe o foco e o clique é o botão.
 */
function Prova({ id, rotulo, ajuda, deQuem, arquivo, erro, aoEscolher }: PropsDaProva) {
  const entrada = useRef<HTMLInputElement | null>(null)
  const idDoRotulo = `${id}-rotulo`
  const idDoErro = `${id}-erro`
  const aoMudar = (evento: ChangeEvent<HTMLInputElement>) => {
    aoEscolher(evento.target.files?.[0] ?? null)
    // Limpa o campo para escolher o mesmo arquivo de novo depois de trocar.
    evento.target.value = ''
  }
  return (
    <div role="group" aria-labelledby={idDoRotulo}>
      <p className={css.rotuloDaProva} id={idDoRotulo}>
        {rotulo}
      </p>
      <p className={`${fl.ajuda} ${css.ajudaDaProva}`}>{ajuda}</p>
      <div className={[css.arquivo, arquivo ? null : css.vazio, erro ? css.arquivoComErro : null].filter(Boolean).join(' ')}>
        <span className={css.nomeDoArquivo}>
          {arquivo ? (
            <>
              {arquivo.name}
              <small>{tamanhoLegivel(arquivo.size)}</small>
            </>
          ) : (
            'Nenhum arquivo'
          )}
        </span>
        <Botao
          id={id}
          variante={arquivo ? 'neutro' : 'contorno'}
          aria-label={`${arquivo ? 'Trocar' : 'Escolher'} o arquivo ${deQuem}`}
          aria-describedby={erro ? idDoErro : undefined}
          onClick={() => entrada.current?.click()}
        >
          {arquivo ? 'Trocar' : 'Escolher'}
        </Botao>
        <input ref={entrada} type="file" accept={ACEITA} className={comum.soLeitor} tabIndex={-1} aria-hidden="true" onChange={aoMudar} />
      </div>
      {erro ? (
        <p className={css.erroDaProva} id={idDoErro} role="alert">
          {erro}
        </p>
      ) : null}
    </div>
  )
}
