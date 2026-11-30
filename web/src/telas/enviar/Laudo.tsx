// O laudo depois do envio: a mesma tela de Enviar.tsx continua aqui, em /c/:childId/laudo/:documentId, e dá para sair
// e voltar. Cada estado do documento tem a sua vista: lendo, recusado, sem leitura, a conferência, o conferido e o laudo
// da família que a médica confere também. A fase vem da máquina do envio (src/dominio/envio/maquina.ts); o documento
// é consultado de novo só enquanto a leitura anda e a aba está visível (useDocumento, acompanhar.ts).
import { useEffect, useState } from 'react'
import { useParams } from 'react-router'
import { useDocumento } from '../../api/consultas.ts'
import { ErroDaApi } from '../../api/erros.ts'
import type { Conferencia, Documento } from '../../api/modelos.ts'
import { avancar, INICIO, type Fase } from '../../dominio/envio/maquina.ts'
import { dataCurta, laboratorioCurto, plural, tituloDoLaudo } from '../../dominio/formatar.ts'
import { Carregando } from '../../moldura/Carregando.tsx'
import { FalhaNaBusca } from '../../moldura/FalhaNaBusca.tsx'
import { useCriancaDaRota } from '../../moldura/Sessao.tsx'
import { useTituloDaAba } from '../../moldura/topoDaCasa.ts'
import { CARREGANDO } from '../../textos/comuns.ts'
import { TITULO_DA_ABA } from '../../textos/sessao.ts'
import type { TopoDaTarefa } from './Arranjo.tsx'
import { Conferido, LaudoDaFamilia, type Fecho } from './Conferido.tsx'
import { Conferir } from './Conferir.tsx'
import css from './enviar.module.css'
import { AguardandoQuemEnviou, Descartado, Encerrado, Lendo, Recusado, SemLeitura } from './Leitura.tsx'
import { esquecerDocumento } from './noAparelho.ts'
import { ehDaCrianca } from './regra.ts'
import { FALHA_DO_LAUDO } from './textos.ts'
import type { BuscaQueFalhou } from './Valores.tsx'

/** O laudo aberto no endereço de outra criança: a tela diz "não encontramos", como num endereço que não existe. */
const NAO_E_DESTA_CRIANCA = new ErroDaApi('nao_encontrado', 404, null, 'documento')

/** A fase da tela para um documento que já existe: a máquina do envio, retomada e alimentada com ele. */
export function faseDoLaudo(doc: Documento): Fase {
  const retomada = avancar(INICIO, { tipo: 'retomar', documentId: doc.id, agora: 0 })
  return avancar(retomada, { tipo: 'documento_chegou', documento: doc.doContrato, agora: 0 })
}

/** O topo do laudo lido: o laboratório e a coleta; embaixo, as páginas e os valores lidos. */
export function topoDoLaudo(doc: Documento, c: Conferencia | null, dataInformada: string | null = null): TopoDaTarefa {
  const coleta = doc.dataColeta ?? dataInformada
  const semData = c?.dataDaColeta.precisaInformar ? (c.dataDaColeta.lida ? 'data da coleta a conferir' : 'data da coleta a informar') : null
  const quando = coleta ? `coleta em ${dataCurta(coleta)}` : semData
  const titulo = tituloDoLaudo(doc.laboratorio)
  const paginas = doc.totalDePaginas ?? c?.paginas.length ?? null
  const segunda = [
    doc.origem === 'familia' && !doc.enviadoPorVoce ? 'Enviado pela família' : null,
    paginas === null ? null : plural(paginas, 'página', 'páginas'),
    c ? plural(c.totalDeValores, 'valor lido', 'valores lidos') : null,
  ].filter(Boolean)
  const curto = doc.laboratorio ? `Laudo ${laboratorioCurto(doc.laboratorio)}` : 'Laudo de exames'
  // A linha do topo tem lugar para uns 60 caracteres: com laboratório de nome longo, a coleta desce para a segunda
  // linha ("Coleta em 12/08/2024, 1 página, 14 valores lidos"), como na maquete lido-c.
  const completo = quando ? `${titulo}, ${quando}` : titulo
  const longo = completo.length > 62 && quando !== null
  const linha2 = longo && quando ? [quando.charAt(0).toUpperCase() + quando.slice(1), ...segunda] : segunda
  return {
    apoio: longo ? titulo : completo,
    apoio2: linha2.length > 0 ? linha2.join(', ') : undefined,
    apoioTelefone: `${curto}, ${coleta ? dataCurta(coleta) : 'sem data'}`,
  }
}

export default function Laudo() {
  const { childId = '', crianca } = useCriancaDaRota()
  const { documentId = '' } = useParams()
  const documento = useDocumento(documentId, childId)
  const [fecho, setFecho] = useState<Fecho | null>(null)
  const [viuLer, setViuLer] = useState(false)
  /** O laudo descartado nesta visita: a tela guarda o que sabia dele, porque o back já não o mostra. */
  const [descartado, setDescartado] = useState<Documento | null>(null)
  const emAndamento = documento.data?.emAndamento ?? false
  useEffect(() => {
    if (emAndamento) setViuLer(true)
  }, [emAndamento])
  // O nome da tela na aba do navegador: "Conferir laudo" enquanto quem olha confere (ou confere também); "Laudo" antes
  // e depois.
  const doDocumento = documento.data
  const fase = doDocumento === undefined || descartado ? null : faseDoLaudo(doDocumento).fase
  const conferindo =
    doDocumento !== undefined &&
    ((fase === 'conferir' && doDocumento.podeConferir) || (fase === 'conferido' && doDocumento.podeConferirTambem && fecho === null))
  useTituloDaAba(conferindo ? TITULO_DA_ABA.conferirLaudo : TITULO_DA_ABA.laudo)

  if (descartado && crianca) return <Descartado doc={descartado} childId={childId} nomeDaCrianca={crianca.nome} />

  // A falha toma a tela só sem documento na tela, ou quando ele deixou de existir para quem olha. Com o documento já
  // na tela, uma nova busca que falha (depois de confirmar, com a rede caída) vira aviso, e a tela continua.
  const sumiu = documento.isError && documento.error.tipo === 'nao_encontrado'
  const doc = documento.data
  const deOutraCrianca = doc !== undefined && !ehDaCrianca(doc, childId)
  if (doc === undefined || sumiu || deOutraCrianca) {
    if (doc === undefined && !documento.isError) return <Carregando texto={CARREGANDO.buscando('o documento')} />
    // 404 vale para "não existe" e para "não é para esta conta": a folha diz "não encontramos", sem dizer qual.
    return (
      <FalhaNaBusca
        classeDaTela={css.falhaDaBusca}
        titulo={FALHA_DO_LAUDO}
        erro={deOutraCrianca ? NAO_E_DESTA_CRIANCA : documento.error}
        tentando={documento.isFetching}
        aoTentarDeNovo={() => void documento.refetch()}
        naoEncontradoLevaAsCriancas
      />
    )
  }
  if (!crianca) return null
  const buscaDoDocumento: BuscaQueFalhou | null = documento.isError
    ? { erro: documento.error, tentando: documento.isFetching, tentarDeNovo: () => void documento.refetch() }
    : null
  const podeEnviar = crianca.pode.enviarDocumento

  switch (faseDoLaudo(doc).fase) {
    case 'recusado':
      return <Recusado doc={doc} childId={childId} podeEnviar={podeEnviar} />
    case 'sem_leitura':
      return <SemLeitura doc={doc} childId={childId} />
    case 'encerrado':
      return <Encerrado doc={doc} childId={childId} podeEnviar={podeEnviar} />
    case 'conferir':
      if (!doc.podeConferir) return <AguardandoQuemEnviou doc={doc} />
      return (
        <Conferir
          doc={doc}
          childId={childId}
          nomeDaCrianca={crianca.nome}
          topo={(c, data) => topoDoLaudo(doc, c, data)}
          aoConfirmar={() => setFecho('confirmou')}
          aoDescartar={() => {
            esquecerDocumento(doc.id)
            setDescartado(doc)
          }}
          buscaDoDocumento={buscaDoDocumento}
        />
      )
    case 'conferido':
      if (doc.podeConferirTambem) {
        return (
          <LaudoDaFamilia
            doc={doc}
            crianca={crianca}
            topo={(c) => topoDoLaudo(doc, c)}
            aoConferir={() => setFecho('conferiu')}
            buscaDoDocumento={buscaDoDocumento}
          />
        )
      }
      return (
        <Conferido
          doc={doc}
          crianca={crianca}
          topo={(c) => topoDoLaudo(doc, c)}
          fecho={fecho ?? (viuLer ? 'leu' : null)}
          buscaDoDocumento={buscaDoDocumento}
        />
      )
    default:
      return <Lendo doc={doc} espera={documento.espera} esperarMais={documento.esperarMais} />
  }
}
