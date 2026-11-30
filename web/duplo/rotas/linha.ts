// Linha do tempo (Modules/Timeline/Registros/LinhaDoTempo.cs): entradas conferidas mais os documentos ainda não
// conferidos, do mais novo para o mais antigo, por cursor. Nenhum valor de exame. O descartado nunca entra.
// Back da dev (d4f1cdb): o recusado aparece para quem enviou, para sempre, e cada item traz origem, laboratório,
// coleta (a do cabeçalho, mesmo "para confirmar"), `podeConferir` (sem olhar o estado) e `recusa`.
// Back da demonstração: nada disso, e o recusado não aparece.
// LACUNA (back corrigido): a ordem segue a data do documento (coleta, ou a informada à mão), e o recusado aparece no
// alto para quem enviou, por 7 dias, com o motivo.
import type { StatusNoBack } from '../../contrato/codigos.ts'
import { documentoVisivel, entradaVisivel, temSelo } from '../acesso.ts'
import { conferenciasDoDocumento, itensSemDecisao } from '../conferencia.ts'
import { problema, quem, temODaDev, type Contexto } from '../contexto.ts'
import { json, type RespostaDoDuplo } from '../http.ts'
import type { Documento } from '../tipos.ts'
import { DIA, TAMANHO_DA_PAGINA, codificarCursor, compararPar, decodificarCursor, instante, msDoDia } from '../util.ts'
import { camposDoDocumento, confirmaPelaRegra, documentoPorId, miniaturaDe, podeConferir } from './documentos.ts'

/** Documentos que aparecem como registro enquanto não têm entrada (recusado e indisponível ficam de fora). */
const STATUS_NA_LINHA: readonly StatusNoBack[] = [
  'recebido',
  'limpando',
  'aguardando_leitura',
  'lendo',
  'aguardando_conferencia',
  'sem_leitura_automatica',
  'nao_confirmado',
]

/** Por quanto tempo o recusado fica na linha de quem enviou (escolha do duplo; o back decide no pedido). */
const RECUSADO_VISIVEL_POR = 7 * DIA

/** Chave de ordem do registro sem data de documento (lendo, recusado): no alto, entre si pelo instante. */
const SEM_DATA = Date.parse('9999-12-31T00:00:00Z')

export interface LinhaDaLinhaDoTempo {
  tipo: 'exame' | 'documento' | 'manual'
  status: string
  ms: number
  autor: string
  documentoId: string
  id: string
  dataInformada: string | null
  tipoInformado: string | null
  /** A data do documento (coleta ou informada), para a ordem do back corrigido. */
  dataDoDocumento: string | null
}

function dataDaColeta(documento: Documento): string | null {
  if (documento.dataColetaConfirmada !== null) return documento.dataColetaConfirmada
  return documento.cabecalho?.situacao === 'aceitar' ? documento.cabecalho.dataColeta : null
}

/** A chave do cursor: no back de hoje, o instante de entrada; no corrigido, a data do documento. */
function chave(ctx: Contexto, linha: LinhaDaLinhaDoTempo): { ms: number; id: string } {
  if (!ctx.config.lacunas) return { ms: linha.ms, id: linha.id }
  return { ms: linha.dataDoDocumento === null ? SEM_DATA : msDoDia(linha.dataDoDocumento), id: linha.id }
}

/** As linhas que a pessoa vê, já filtradas por "só os próprios" quando a matriz manda, do mais novo ao mais antigo. */
export function linhasVisiveis(ctx: Contexto): LinhaDaLinhaDoTempo[] {
  const eu = quem(ctx).id
  const { estado, agora, criancaId } = ctx
  const todos = ctx.acesso.permissao === 'sim'
  const linhas: LinhaDaLinhaDoTempo[] = []
  for (const e of estado.entradas) {
    if (e.criancaId !== criancaId || !entradaVisivel(estado, eu, criancaId, e.autor, agora)) continue
    const documento = documentoPorId(ctx, e.documentoId)
    linhas.push({
      tipo: e.tipo,
      status: e.tipo === 'manual' ? 'sem_leitura_automatica' : 'conferido',
      ms: e.criadaEm,
      autor: e.autor,
      documentoId: e.documentoId,
      id: e.id,
      dataInformada: e.dataInformada,
      tipoInformado: e.tipoInformado,
      dataDoDocumento: e.tipo === 'manual' ? e.dataInformada : documento ? dataDaColeta(documento) : null,
    })
  }
  for (const d of estado.documentos) {
    if (d.criancaId !== criancaId) continue
    const recusadoParaQuemEnviou =
      temODaDev(ctx.config) &&
      d.status === 'recusado' &&
      d.enviadoPor === eu &&
      (!ctx.config.lacunas || agora - d.atualizadoEm < RECUSADO_VISIVEL_POR)
    if (!STATUS_NA_LINHA.includes(d.status) && !recusadoParaQuemEnviou) continue
    if (estado.entradas.some((e) => e.documentoId === d.id) || !documentoVisivel(estado, eu, d, agora)) continue
    const pendente = d.status === 'sem_leitura_automatica' || d.status === 'nao_confirmado' || d.status === 'recusado'
    linhas.push({
      tipo: 'documento',
      status: pendente ? d.status : 'aguardando',
      ms: d.enviadoEm,
      autor: d.enviadoPor,
      documentoId: d.id,
      id: d.id,
      dataInformada: null,
      tipoInformado: null,
      dataDoDocumento: d.status === 'recusado' ? null : dataDaColeta(d),
    })
  }
  return linhas.filter((l) => todos || l.autor === eu).sort((a, b) => -compararPar(chave(ctx, a), chave(ctx, b)))
}

/**
 * Desde d4f1cdb, como LinhaDoTempo.cs:46-91 monta: o documento por trás do registro (por junção, também na entrada),
 * o cabeçalho cru e "pode conferir" pela regra, sem olhar o estado (o autor da entrada, ou quem enviou o documento).
 */
function camposDaDev(ctx: Contexto, linha: LinhaDaLinhaDoTempo): Record<string, unknown> {
  const documento = documentoPorId(ctx, linha.documentoId)
  return {
    origem: documento?.origem ?? null,
    laboratorio: documento?.cabecalho?.laboratorio ?? null,
    dataColeta: documento?.cabecalho?.dataColeta ?? null,
    // A regra recebe o autor da linha: na entrada conferida, quem confirmou; no documento pendente, quem enviou.
    podeConferir: documento !== null && confirmaPelaRegra(ctx, { ...documento, enviadoPor: linha.autor }),
    // Só a linha que vem de documents traz a recusa; a entrada da linha do tempo, nunca.
    recusa: linha.id === linha.documentoId ? (documento?.recusa ?? null) : null,
  }
}

/** LACUNA: o que a tela precisa do documento por trás do registro, sem chamada extra. */
function lacunasDoRegistro(ctx: Contexto, linha: LinhaDaLinhaDoTempo): Record<string, unknown> {
  const documento = documentoPorId(ctx, linha.documentoId)
  if (!documento) return {}
  const pendenteDeOutro = linha.status === 'aguardando' && documento.enviadoPor !== quem(ctx).id
  const { podeAbrir, podeBaixar, origem, enviadoPorVoce, podeConferirTambem } = camposDoDocumento(ctx, documento)
  const confere = podeConferir(ctx, documento) && linha.status === 'aguardando'
  return {
    statusDoDocumento: documento.status,
    laboratorio: pendenteDeOutro ? null : (documento.cabecalho?.laboratorio ?? null),
    dataColeta: pendenteDeOutro ? null : dataDaColeta(documento),
    itensAConferir: podeConferir(ctx, documento) ? itensSemDecisao(ctx.estado, documento.id) : null,
    podeAbrir,
    podeBaixar,
    origem,
    dataDoDocumento: pendenteDeOutro ? null : linha.dataDoDocumento,
    enviadoPorVoce,
    podeConferir: confere,
    podeConferirTambem,
    conferencias: conferenciasDoDocumento(ctx.estado, documento),
    recusa: documento.status === 'recusado' ? documento.recusa : null,
    miniatura: miniaturaDe(ctx, documento),
  }
}

/** GET /children/{id}/timeline. Cursor que não se lê: 400 cursor_invalido. */
export function linhaDoTempo(ctx: Contexto): RespostaDoDuplo {
  const bruto = ctx.consulta.get('cursor')
  const depois = decodificarCursor(bruto)
  if (bruto !== null && depois === null) return problema(ctx, 400, 'cursor_invalido', 'O cursor não é válido.')

  const pagina = linhasVisiveis(ctx)
    .filter((l) => depois === null || compararPar(chave(ctx, l), depois) < 0)
    .slice(0, TAMANHO_DA_PAGINA + 1)
  let proximo: string | null = null
  if (pagina.length > TAMANHO_DA_PAGINA) {
    pagina.pop()
    const ultima = pagina[pagina.length - 1]
    if (ultima) {
      const { ms, id } = chave(ctx, ultima)
      proximo = codificarCursor(ms, id)
    }
  }
  const items = pagina.map((l) => ({
    tipo: l.tipo,
    status: l.status,
    data: instante(l.ms),
    autor: l.status === 'aguardando' ? null : l.autor,
    verificado: l.status !== 'aguardando' && temSelo(ctx.estado, l.autor, ctx.agora),
    documentId: l.documentoId,
    dataInformada: l.dataInformada,
    tipoInformado: l.tipoInformado,
    ...(ctx.config.lacunas ? lacunasDoRegistro(ctx, l) : temODaDev(ctx.config) ? camposDaDev(ctx, l) : {}),
  }))
  return json(200, { items, nextCursor: proximo })
}
