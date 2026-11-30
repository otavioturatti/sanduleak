// O motor de leitura simulado e o acompanhamento que o back faz dele.
// consultar() responde como GET /leituras/{protocolo} do módulo de ingestão, em função do tempo desde o envio.
// aplicar() é o IngestionPoller do back (Documents/Acompanhar/IngestionPoller.cs): máquina de estados só para a
// frente, páginas, cabeçalho, leituras das páginas prontas e "conferido" direto quando tudo já foi confirmado.
// Nada roda sozinho: sincronizar() é chamado no começo de cada pedido, com o instante do pedido.
import type { StatusDoDocumento, StatusNoBack } from '../contrato/codigos.ts'
import { VERSOES_DA_RECUSA, VERSOES_DO_MOTOR } from './catalogo.ts'
import { CRIANCA, TEMPOS, cenarioPorNome, type PaginaDoCenario } from './cenarios.ts'
import { LAUDO_ANTIGO_DE_ABRIL, LAUDO_ANTIGO_DE_OUTUBRO, type DocumentoDoLaudo, type ItemDoMotor, type Laudo } from './laudos.ts'
import type { Documento, Estado } from './tipos.ts'

/** O que o motor sabe de um documento: as páginas com os seus tempos e, se for o caso, a recusa. */
export interface Roteiro {
  documento: DocumentoDoLaudo
  paginas: PaginaDoCenario[]
  recusa: string | null
}

export type EstadoDoModulo = 'recebido' | 'abrindo' | 'aguardando_leitura' | 'lendo' | 'pronto' | 'recusado'

export interface ConsultaDoMotor {
  estado: EstadoDoModulo
  recusa: string | null
  versoes: Readonly<Record<string, string>>
  documento: (DocumentoDoLaudo & { paginas: number }) | null
  paginas: { numero: number; estado: string; itens: ItemDoMotor[] }[] | null
}

/** Laudos antigos do estado "base": o motor ainda tem a cópia e as imagens deles. */
export const ROTEIROS_ANTIGOS: Readonly<Record<string, Laudo>> = {
  'antigo-2023-04': LAUDO_ANTIGO_DE_ABRIL,
  'antigo-2023-10': LAUDO_ANTIGO_DE_OUTUBRO,
}

export function roteiroDo(documento: Documento): Roteiro | null {
  const roteiro = roteiroDoCenario(documento)
  // Só troca o nome certo do acervo: o nome lido errado de propósito (nome-diferente) continua errado.
  if (roteiro === null || documento.pacienteImpresso === null || roteiro.documento.paciente !== CRIANCA.nome) return roteiro
  return { ...roteiro, documento: { ...roteiro.documento, paciente: documento.pacienteImpresso } }
}

function roteiroDoCenario(documento: Documento): Roteiro | null {
  const antigo = ROTEIROS_ANTIGOS[documento.cenario]
  if (antigo) {
    return {
      documento: antigo.documento,
      paginas: antigo.paginas.map((p) => ({ ...p, lendoEm: 0, prontaEm: 0 })),
      recusa: null,
    }
  }
  const cenario = cenarioPorNome(documento.cenario)
  if (!cenario) return null
  return {
    documento: cenario.documento,
    paginas: cenario.paginas,
    recusa: cenario.recusa ? (documento.recusaPedida ?? cenario.recusa) : null,
  }
}

/** GET /leituras/{protocolo}, decorrido `e` milissegundos do relógio da leitura desde o envio. */
export function consultar(roteiro: Roteiro, e: number): ConsultaDoMotor {
  if (roteiro.recusa !== null && e >= TEMPOS.recusa) {
    return { estado: 'recusado', recusa: roteiro.recusa, versoes: VERSOES_DA_RECUSA, documento: null, paginas: null }
  }
  if (e < TEMPOS.limpando) return { estado: 'recebido', recusa: null, versoes: VERSOES_DA_RECUSA, documento: null, paginas: null }
  if (e < TEMPOS.aguardandoLeitura || roteiro.recusa !== null) {
    return { estado: 'abrindo', recusa: null, versoes: VERSOES_DA_RECUSA, documento: null, paginas: null }
  }

  const paginas = roteiro.paginas.map((p, i) => {
    let estado: string
    if (e < p.lendoEm) estado = 'aguardando'
    else if (p.prontaEm === null || e < p.prontaEm) estado = 'lendo'
    else estado = p.falha ? 'falhou' : 'pronta'
    return { numero: i + 1, estado, itens: estado === 'pronta' ? p.itens : [] }
  })
  // Laboratório, paciente e datas saem da leitura: até alguma página ficar pronta, o motor ainda não sabe.
  const lida = paginas.some((p) => p.estado === 'pronta')
  const d = roteiro.documento
  const documento = {
    paginas: paginas.length,
    laboratorio: lida ? d.laboratorio : null,
    paciente: lida ? d.paciente : null,
    dataColeta: lida ? d.dataColeta : null,
    dataLiberacao: lida ? d.dataLiberacao : null,
  }
  let estado: EstadoDoModulo = 'aguardando_leitura'
  if (paginas.every((p) => p.estado === 'pronta' || p.estado === 'falhou')) estado = 'pronto'
  else if (paginas.some((p) => p.estado !== 'aguardando')) estado = 'lendo'
  return { estado, recusa: null, versoes: VERSOES_DO_MOTOR, documento, paginas }
}

/** DocumentStateMachine.FromModule */
function statusDoModulo(consulta: ConsultaDoMotor): StatusDoDocumento {
  switch (consulta.estado) {
    case 'recebido':
      return 'recebido'
    case 'abrindo':
      return 'limpando'
    case 'aguardando_leitura':
      return 'aguardando_leitura'
    case 'lendo':
      return 'lendo'
    case 'recusado':
      return 'recusado'
    case 'pronto':
      return (consulta.paginas ?? []).some((p) => p.estado === 'pronta') ? 'aguardando_conferencia' : 'sem_leitura_automatica'
  }
}

const FINAIS: readonly StatusNoBack[] = ['conferido', 'nao_confirmado', 'recusado', 'indisponivel_no_motor', 'descartado']

/** Estado final (DocumentStateMachine.cs): o documento não sai dele, nem para "descartado". */
export function ehFinal(status: StatusNoBack): boolean {
  return FINAIS.includes(status)
}

function ordem(status: StatusNoBack): number {
  switch (status) {
    case 'recebido':
      return 0
    case 'limpando':
      return 1
    case 'aguardando_leitura':
      return 2
    case 'lendo':
      return 3
    case 'aguardando_conferencia':
    case 'sem_leitura_automatica':
      return 4
    default:
      return 5
  }
}

/** DocumentStateMachine.CanMove: só para a frente; estado final não sai; recusa só antes de abrir. */
export function podeMover(de: StatusNoBack, para: StatusNoBack): boolean {
  if (de === para) return true
  if (FINAIS.includes(de)) return false
  if (para === 'recusado') return de === 'recebido' || de === 'limpando'
  if (para === 'indisponivel_no_motor' || para === 'descartado') return true
  return ordem(para) > ordem(de)
}

/** Estados em que o back ainda consulta o motor (o poller só pega estes). */
export const STATUS_ACOMPANHADOS: readonly StatusNoBack[] = ['recebido', 'limpando', 'aguardando_leitura', 'lendo']

/** IngestionPoller.ApplyAsync para um documento. */
export function aplicar(estado: Estado, documento: Documento, consulta: ConsultaDoMotor, agora: number, novoId: () => string): void {
  const anterior = documento.status
  const alvo = statusDoModulo(consulta)
  let status = podeMover(anterior, alvo) ? alvo : anterior

  if (consulta.paginas !== null) {
    for (const pagina of consulta.paginas) {
      const gravada = estado.paginas.find((p) => p.documentoId === documento.id && p.numero === pagina.numero)
      if (gravada) gravada.estado = pagina.estado
      else estado.paginas.push({ documentoId: documento.id, numero: pagina.numero, estado: pagina.estado, confirmadaEm: null, confirmadaPor: null })
      if (pagina.estado !== 'pronta') continue
      for (const item of pagina.itens) {
        const existe = estado.leituras.some((l) => l.documentoId === documento.id && l.pagina === pagina.numero && l.ordem === item.ordem)
        if (existe) continue
        estado.leituras.push({
          id: novoId(),
          documentoId: documento.id,
          pagina: pagina.numero,
          ordem: item.ordem,
          impresso: { ...item.impresso },
          exameId: item.exameId,
          valor: item.valor,
          unidade: item.unidade,
          valorPadrao: item.valorPadrao,
          unidadePadrao: item.unidadePadrao,
          situacao: item.situacao,
          motivos: [...item.motivos],
          criadaEm: agora,
        })
      }
    }
  }

  if (consulta.documento !== null) {
    const d = consulta.documento
    documento.cabecalho = {
      laboratorio: d.laboratorio,
      paciente: d.paciente,
      dataColeta: d.dataColeta?.valor ?? null,
      situacao: d.dataColeta?.situacao ?? null,
      motivos: d.dataColeta ? [...d.dataColeta.motivos] : [],
      dataLiberacao: d.dataLiberacao,
    }
    documento.totalDePaginas = d.paginas
  }

  // Páginas podem ser confirmadas enquanto o motor ainda lê: sem página pronta por confirmar, vai direto a conferido.
  if (status === 'aguardando_conferencia' && todasAsProntasConfirmadas(estado, documento.id)) status = 'conferido'

  documento.status = status
  documento.estadoDoModulo = consulta.estado
  if (consulta.recusa !== null) documento.recusa = consulta.recusa
  documento.versoes = consulta.versoes
  documento.atualizadoEm = agora

  if (status === 'conferido' && anterior !== 'conferido') {
    const temResultados = estado.resultados.some((r) => r.documentoId === documento.id)
    registrarConferido(estado, documento, temResultados, agora, novoId)
  }
}

export function todasAsProntasConfirmadas(estado: Estado, documentoId: string): boolean {
  return !estado.paginas.some((p) => p.documentoId === documentoId && p.estado === 'pronta' && p.confirmadaEm === null)
}

/** TimelineWriter.RecordConferidoAsync: uma entrada por documento conferido, com quem enviou como autor. */
export function registrarConferido(
  estado: Estado,
  documento: Documento,
  temResultados: boolean,
  agora: number,
  novoId: () => string,
): void {
  estado.entradas.push({
    id: novoId(),
    criancaId: documento.criancaId,
    tipo: temResultados ? 'exame' : 'documento',
    documentoId: documento.id,
    autor: documento.enviadoPor,
    criadaEm: agora,
    dataInformada: null,
    tipoInformado: null,
  })
}

/**
 * Faz cada documento acompanhado andar até onde o relógio da leitura diz. Com as lacunas, o laudo lido sem nenhuma
 * dúvida entra conferido sem toque (decisão 1 da rodada 2): `aoTerminarSemDuvida` confirma as páginas.
 */
export function sincronizar(
  estado: Estado,
  agora: number,
  velocidade: number,
  novoId: () => string,
  aoTerminarLeitura?: (documento: Documento) => void,
): void {
  for (const documento of estado.documentos) {
    if (!STATUS_ACOMPANHADOS.includes(documento.status)) continue
    const roteiro = roteiroDo(documento)
    if (!roteiro) continue
    aplicar(estado, documento, consultar(roteiro, (agora - documento.enviadoEm) * velocidade), agora, novoId)
    if (documento.status === 'aguardando_conferencia') aoTerminarLeitura?.(documento)
  }
}

/** GET /leituras/{protocolo}/paginas/{n}.png: o nome da imagem no acervo, ou nulo (404 do motor). */
export function imagemDaPagina(documento: Documento, numero: number): string | null {
  return roteiroDo(documento)?.paginas[numero - 1]?.imagem ?? null
}
