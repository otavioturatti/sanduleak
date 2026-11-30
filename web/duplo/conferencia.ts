// A parte de "confirmar a página" que grava (Exams/ConfirmarPagina/ConfirmarPagina.cs, do UPDATE da página em diante).
// Usada pela rota e pelo estado inicial, que monta os laudos antigos já conferidos pelo mesmo caminho.
import { exameDoCatalogo } from './catalogo.ts'
import { registrarConferido, todasAsProntasConfirmadas } from './motor.ts'
import type { Documento, Estado } from './tipos.ts'
import { instante, nomeConfere } from './util.ts'

/**
 * Reserva a página, grava um resultado por item com exame (menos "não é exame"), na unidade padrão do catálogo,
 * e vira o documento para "conferido" quando não sobra página pronta por confirmar. Devolve quantos resultados gravou.
 */
export function gravarConfirmacao(
  estado: Estado,
  documento: Documento,
  numero: number,
  usuarioId: string,
  dataColeta: string,
  agora: number,
  novoId: () => string,
): number {
  const pagina = estado.paginas.find((p) => p.documentoId === documento.id && p.numero === numero)
  if (!pagina) throw new Error('página inexistente')
  pagina.confirmadaEm = agora
  pagina.confirmadaPor = usuarioId

  const itens = estado.leituras
    .filter((l) => l.documentoId === documento.id && l.pagina === numero && l.exameId !== null)
    .sort((a, b) => a.ordem - b.ordem)
  let gravados = 0
  for (const leitura of itens) {
    const decisao = estado.decisoes.get(leitura.id)
    if ((decisao?.decisao ?? 'certo') === 'nao_e_exame') continue
    const valor = decisao?.decisao === 'corrigido' ? decisao.valorCorrigido : leitura.valorPadrao
    if (valor === null || leitura.exameId === null) continue
    estado.resultados.push({
      id: novoId(),
      criancaId: documento.criancaId,
      exameId: leitura.exameId,
      valor,
      unidade: exameDoCatalogo(leitura.exameId)?.unidadePadrao ?? leitura.unidadePadrao,
      referencia: leitura.impresso.referencia,
      dataColeta,
      laboratorio: documento.cabecalho?.laboratorio ?? null,
      documentoId: documento.id,
      leituraId: leitura.id,
      confirmadoPor: usuarioId,
      confirmadoEm: agora,
    })
    gravados++
  }
  documento.dataColetaConfirmada ??= dataColeta

  if (documento.status === 'aguardando_conferencia' && todasAsProntasConfirmadas(estado, documento.id)) {
    documento.status = 'conferido'
    documento.atualizadoEm = agora
    const temResultados = estado.resultados.some((r) => r.documentoId === documento.id)
    registrarConferido(estado, documento, temResultados, agora, novoId)
  }
  return gravados
}

/** Itens em "confirmar" ainda sem decisão, em páginas não confirmadas. */
export function itensSemDecisao(estado: Estado, documentoId: string, numero?: number): number {
  const confirmadas = new Set(
    estado.paginas.filter((p) => p.documentoId === documentoId && p.confirmadaEm !== null).map((p) => p.numero),
  )
  return estado.leituras.filter(
    (l) =>
      l.documentoId === documentoId &&
      (numero === undefined || l.pagina === numero) &&
      !confirmadas.has(l.pagina) &&
      l.situacao === 'confirmar' &&
      !estado.decisoes.has(l.id),
  ).length
}

/** Confirma, em nome de `usuarioId`, toda página lida ainda não confirmada. Devolve quantos resultados gravou. */
export function confirmarTodas(
  estado: Estado,
  documento: Documento,
  usuarioId: string,
  dataColeta: string,
  agora: number,
  novoId: () => string,
): number {
  const abertas = estado.paginas
    .filter((p) => p.documentoId === documento.id && p.estado === 'pronta' && p.confirmadaEm === null)
    .sort((a, b) => a.numero - b.numero)
  let gravados = 0
  for (const pagina of abertas) gravados += gravarConfirmacao(estado, documento, pagina.numero, usuarioId, dataColeta, agora, novoId)
  return gravados
}

/**
 * LACUNA (decisão 1 da rodada 2): laudo lido sem nenhuma dúvida entra conferido, sem toque, em nome de quem enviou.
 * Não vale com item em dúvida, data da coleta em dúvida ou nome que não confere: aí a pessoa precisa olhar.
 */
export function confirmarSemDuvida(estado: Estado, documento: Documento, agora: number, novoId: () => string): void {
  if (documento.status !== 'aguardando_conferencia') return
  const c = documento.cabecalho
  if (c === null || c.situacao !== 'aceitar' || c.dataColeta === null) return
  const crianca = estado.criancas.find((x) => x.id === documento.criancaId)
  if (crianca === undefined || nomeConfere(c.paciente, crianca.nome) === false) return
  if (estado.leituras.some((l) => l.documentoId === documento.id && l.situacao === 'confirmar')) return
  confirmarTodas(estado, documento, documento.enviadoPor, c.dataColeta, agora, novoId)
}

/** O profissional já conferiu também este laudo (documents.validations). */
export function validou(estado: Estado, documentoId: string, usuarioId: string): boolean {
  return estado.validacoes.some((v) => v.documentoId === documentoId && v.usuarioId === usuarioId)
}

/** LACUNA: quem conferiu o laudo, na ordem: quem enviou (ao confirmar a última página) e quem conferiu também. */
export function conferenciasDoDocumento(
  estado: Estado,
  documento: Documento,
): { userId: string; origem: 'familia' | 'profissional'; em: string }[] {
  const lista: { userId: string; origem: 'familia' | 'profissional'; ms: number }[] = []
  if (documento.status === 'conferido') {
    const confirmadas = estado.paginas.filter((p) => p.documentoId === documento.id && p.confirmadaEm !== null)
    const ultima = confirmadas.sort((a, b) => (b.confirmadaEm ?? 0) - (a.confirmadaEm ?? 0))[0]
    if (ultima?.confirmadaPor) lista.push({ userId: ultima.confirmadaPor, origem: documento.origem, ms: ultima.confirmadaEm ?? 0 })
  }
  for (const v of estado.validacoes) {
    if (v.documentoId === documento.id) lista.push({ userId: v.usuarioId, origem: 'profissional', ms: v.em })
  }
  return lista.sort((a, b) => a.ms - b.ms).map((c) => ({ userId: c.userId, origem: c.origem, em: instante(c.ms) }))
}
