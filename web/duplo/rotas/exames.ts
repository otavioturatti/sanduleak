// Exames (Modules/Exams): leituras de um documento, decisão por item, confirmação da página, exames e curva.
// Nada aqui interpreta valor: a referência sai como o texto impresso no laudo.
import { CATALOGO, exameDoCatalogo } from '../catalogo.ts'
import { confirmarTodas, conferenciasDoDocumento, gravarConfirmacao, itensSemDecisao } from '../conferencia.ts'
import { resultadoVisivel } from '../acesso.ts'
import { ehADemonstracao, naoEncontrado, numero, problema, quem, temODaDev, texto, type Contexto } from '../contexto.ts'
import { json, type RespostaDoDuplo } from '../http.ts'
import type { Documento, LeituraGravada, Resultado } from '../tipos.ts'
import { arredondar, diaUtc, lerDia, nomeConfere } from '../util.ts'
import {
  confirmaPelaRegra,
  documentoAtivo,
  documentoPorId,
  documentoVisto,
  paginaLiberada,
  podeBaixarDocumento,
  podeConferir,
  podeConferirTambem,
} from './documentos.ts'

function normalizarUnidade(unidade: string): string {
  return unidade.replace(/\s+/g, '').toLowerCase()
}

/** Conversões que o catálogo do motor faz entre a unidade impressa e a padrão (laudos.ts usa as mesmas). */
const FATORES: Readonly<Record<string, number>> = {
  'x10³/µl>/mm³': 1000,
  'x10⁶/µl>milhões/mm³': 1,
  'uui/ml>µui/ml': 1,
  'ui/l>u/l': 1,
}

/**
 * LACUNA (proposta nossa): o fator da unidade impressa para a padrão. Item convertido pelo leitor: a razão entre os
 * dois valores; item em dúvida: a tabela de conversões. Unidade impressa ilegível ("x103/µL"): desconhecido.
 */
export function fatorDoPapel(leitura: Pick<LeituraGravada, 'impresso' | 'valor' | 'valorPadrao'>, unidadePadrao: string | null): number | null {
  const impressa = leitura.impresso.unidade
  if (unidadePadrao === null || impressa === null) return null
  if (leitura.valor !== null && leitura.valorPadrao !== null && leitura.valor !== 0) {
    return Number((leitura.valorPadrao / leitura.valor).toPrecision(12))
  }
  if (normalizarUnidade(impressa) === normalizarUnidade(unidadePadrao)) return 1
  return FATORES[`${normalizarUnidade(impressa)}>${normalizarUnidade(unidadePadrao)}`] ?? null
}

/**
 * GET /documents/{id}/readings (LeiturasDoDocumento.cs). Descartado: 404. No back da demonstração (6ca5f58) quem tem
 * "só os próprios" em LeiturasDoDocumento (essencial, revogado) lê só o documento que pode confirmar, e o revogado não
 * vê mais o nome da criança (nomeConfere nulo).
 */
export function leituras(ctx: Contexto): RespostaDoDuplo {
  const doc = documentoAtivo(ctx, ctx.parametros['documentId'])
  if (!doc) return naoEncontrado(ctx)
  const demonstracao = ehADemonstracao(ctx.config)
  if (demonstracao && ctx.acesso.permissao !== 'sim' && !confirmaPelaRegra(ctx, doc)) return naoEncontrado(ctx)
  const crianca = demonstracao && ctx.acesso.perfil === 'revogado' ? undefined : ctx.estado.criancas.find((c) => c.id === doc.criancaId)
  const c = doc.cabecalho
  const paginas = ctx.estado.paginas
    .filter((p) => p.documentoId === doc.id)
    .sort((a, b) => a.numero - b.numero)
    .map((p) => ({
      numero: p.numero,
      estado: p.estado,
      confirmada: p.confirmadaEm !== null,
      itens: ctx.estado.leituras
        .filter((l) => l.documentoId === doc.id && l.pagina === p.numero)
        .sort((a, b) => a.ordem - b.ordem)
        .map((l) => {
          const decisao = ctx.estado.decisoes.get(l.id)
          const exame = exameDoCatalogo(l.exameId)
          // Back da demonstração e corrigido (R4-1, 019d631): a unidade em que o valor entra sai também no item que o
          // leitor não converteu. O back da dev manda o std_unit cru, nulo nesse item.
          const unidadePadrao =
            ctx.config.lacunas || ehADemonstracao(ctx.config) ? (exame?.unidadePadrao ?? l.unidadePadrao) : l.unidadePadrao
          return {
            readingId: l.id,
            ordem: l.ordem,
            impresso: { exame: l.impresso.exame, valor: l.impresso.valor, unidade: l.impresso.unidade, referencia: l.impresso.referencia },
            exameId: l.exameId,
            exameNome: exameDoCatalogo(l.exameId)?.nome ?? null,
            valor: l.valor,
            unidade: l.unidade,
            valorPadrao: l.valorPadrao,
            unidadePadrao,
            situacao: l.situacao,
            motivos: [...l.motivos],
            decisao: decisao?.decisao ?? null,
            valorCorrigido: decisao?.valorCorrigido ?? null,
            ...(ctx.config.lacunas
              ? {
                  fatorDoPapel: fatorDoPapel(l, unidadePadrao),
                  casasDecimais: exame?.casasDecimais ?? null,
                  decididaPor: decisao?.decididaPor ?? null,
                }
              : {}),
          }
        }),
    }))
  return json(200, {
    nomeConfere: crianca === undefined ? null : nomeConfere(c?.paciente ?? null, crianca.nome),
    dataColeta: c && c.situacao !== null ? { valor: c.dataColeta, situacao: c.situacao, motivos: [...c.motivos] } : null,
    paginas,
  })
}

function paginaJaConfirmada(ctx: Contexto): RespostaDoDuplo {
  return problema(ctx, 409, 'pagina_ja_confirmada', 'A página já foi confirmada.')
}

/**
 * Desde d4f1cdb (DecidirLeitura.cs:63,71-73): "corrigido" exige a unidade em que o valor foi informado, igual à unidade
 * padrão do exame no catálogo, sem diferença de maiúsculas; o back não converte. Exame fora do catálogo aceita qualquer
 * unidade não vazia. Nulo: a unidade serve. O back da demonstração não lê o campo.
 */
function problemaDaUnidade(ctx: Contexto, leitura: LeituraGravada): string | null {
  if (!temODaDev(ctx.config)) return null
  const informada = texto(ctx, 'unidadeCorrigida')?.trim() ?? ''
  if (informada === '') return 'Informe a unidade em que está digitando o valor corrigido.'
  const exame = exameDoCatalogo(leitura.exameId)
  if (exame && informada.toUpperCase() !== exame.unidadePadrao.toUpperCase()) {
    return `A unidade informada não é a unidade padrão deste exame (${exame.unidadePadrao}). Digite o valor já nessa unidade: a API não converte valores automaticamente.`
  }
  return null
}

/**
 * POST /readings/{id}/decision (DecidirLeitura.cs). Ordem das checagens como no back: leitura de documento que a
 * pessoa não pode conferir (ou descartado), 404; página confirmada, 409; decisão inválida, 400. Vale a última decisão.
 */
export function decidir(ctx: Contexto): RespostaDoDuplo {
  const leitura = ctx.estado.leituras.find((l) => l.id === ctx.parametros['readingId'])
  const doc = leitura ? documentoVisto(ctx, leitura.documentoId) : null
  // LACUNA (decisão do Arthur, 28/11/2026): a médica nível tudo muda um valor do laudo que a família já conferiu.
  const depoisDaFamilia = doc !== null && ctx.config.lacunas && podeConferirTambem(ctx, doc)
  if (!leitura || !doc || !(podeConferir(ctx, doc) || depoisDaFamilia)) return naoEncontrado(ctx)
  const pagina = ctx.estado.paginas.find((p) => p.documentoId === doc.id && p.numero === leitura.pagina)
  if (pagina?.confirmadaEm != null) return depoisDaFamilia ? mudarDepoisDaFamilia(ctx, doc, leitura) : paginaJaConfirmada(ctx)

  const decisao = texto(ctx, 'decisao')
  const corrigido = numero(ctx, 'valorCorrigido')
  let motivo: string | null = null
  if (decisao === 'nao_e_exame') motivo = null
  else if (decisao === 'certo') {
    if (leitura.exameId === null || leitura.valorPadrao === null) {
      motivo = 'Este item não tem conversão segura: corrija o valor ou marque que não é exame.'
    }
  } else if (decisao === 'corrigido') {
    if (corrigido === null) motivo = 'Informe o valor corrigido.'
    else if (leitura.exameId === null) motivo = 'O exame deste item não foi reconhecido: marque que não é exame.'
    else motivo = problemaDaUnidade(ctx, leitura)
  } else motivo = 'Decisão precisa ser certo, corrigido ou nao_e_exame.'
  if (motivo !== null || decisao === null) return problema(ctx, 400, 'decisao_invalida', motivo ?? '')

  ctx.estado.decisoes.set(leitura.id, {
    leituraId: leitura.id,
    decisao: decisao as 'certo' | 'corrigido' | 'nao_e_exame',
    valorCorrigido: decisao === 'corrigido' ? corrigido : null,
    unidadeCorrigida: decisao === 'corrigido' && temODaDev(ctx.config) ? (texto(ctx, 'unidadeCorrigida')?.trim() ?? null) : null,
    decididaPor: quem(ctx).id,
    decididaEm: ctx.agora,
  })
  return { status: 204, cabecalhos: {}, corpo: new Uint8Array(0) }
}

/**
 * LACUNA (proposta nossa, decisão do Arthur de 28/11/2026): no laudo que a família enviou e conferiu, a médica nível
 * tudo muda um valor antes de "Conferir também". Só "corrigido", só em exame reconhecido. A decisão passa a ser dela
 * (`decididaPor`) e, como a tabela de resultados é só de inserção, nasce um resultado novo com o nome dela, ligado ao
 * anterior, que sai da curva.
 */
function mudarDepoisDaFamilia(ctx: Contexto, doc: Documento, leitura: LeituraGravada): RespostaDoDuplo {
  const corrigido = numero(ctx, 'valorCorrigido')
  if (texto(ctx, 'decisao') !== 'corrigido' || corrigido === null || leitura.exameId === null) {
    return problema(ctx, 400, 'decisao_invalida', 'Depois da conferência da família, só dá para mudar o valor de um exame reconhecido.')
  }
  const daUnidade = problemaDaUnidade(ctx, leitura)
  if (daUnidade !== null) return problema(ctx, 400, 'decisao_invalida', daUnidade)
  const eu = quem(ctx).id
  ctx.estado.decisoes.set(leitura.id, {
    leituraId: leitura.id,
    decisao: 'corrigido',
    valorCorrigido: corrigido,
    unidadeCorrigida: texto(ctx, 'unidadeCorrigida')?.trim() ?? null,
    decididaPor: eu,
    decididaEm: ctx.agora,
  })
  const anteriores = ctx.estado.resultados.filter((r) => r.leituraId === leitura.id && r.substituidoPor === undefined)
  const novo: Resultado = {
    id: ctx.novoId(),
    criancaId: doc.criancaId,
    exameId: leitura.exameId,
    valor: corrigido,
    unidade: exameDoCatalogo(leitura.exameId)?.unidadePadrao ?? leitura.unidadePadrao,
    referencia: leitura.impresso.referencia,
    dataColeta: anteriores[0]?.dataColeta ?? doc.dataColetaConfirmada ?? doc.cabecalho?.dataColeta ?? diaUtc(ctx.agora),
    laboratorio: doc.cabecalho?.laboratorio ?? null,
    documentoId: doc.id,
    leituraId: leitura.id,
    confirmadoPor: eu,
    confirmadoEm: ctx.agora,
  }
  for (const anterior of anteriores) anterior.substituidoPor = novo.id
  ctx.estado.resultados.push(novo)
  return { status: 204, cabecalhos: {}, corpo: new Uint8Array(0) }
}

/**
 * POST /documents/{id}/pages/{n}/confirm (ConfirmarPagina.cs). Nunca há "confirmar tudo" por cima de item a
 * confirmar: sem decisão em cada um, 409. Data da coleta que não veio como "aceitar" vem no corpo, ou 400.
 */
export function confirmarPagina(ctx: Contexto): RespostaDoDuplo {
  const doc = documentoVisto(ctx, ctx.parametros['documentId'])
  if (!doc || !podeConferirIgnorandoStatus(ctx, doc.id)) return naoEncontrado(ctx)
  const n = Number(ctx.parametros['n'])
  const pagina = ctx.estado.paginas.find((p) => p.documentoId === doc.id && p.numero === n)
  if (pagina?.estado !== 'pronta') return naoEncontrado(ctx)
  if (pagina.confirmadaEm !== null) return paginaJaConfirmada(ctx)
  if (doc.status === 'nao_confirmado' || doc.status === 'descartado') return naoEncontrado(ctx)
  if (itensSemDecisao(ctx.estado, doc.id, n) > 0) {
    return problema(ctx, 409, 'decisoes_pendentes', 'Decida cada item marcado para conferir antes de confirmar.')
  }

  let coleta = doc.cabecalho?.situacao === 'aceitar' ? doc.cabecalho.dataColeta : null
  if (coleta === null) {
    const informada = lerDia(texto(ctx, 'dataColeta'))
    if (informada === null || informada > diaUtc(ctx.agora)) {
      return problema(ctx, 400, 'data_coleta_obrigatoria', 'Informe a data da coleta do laudo.')
    }
    coleta = informada
  }
  const resultados = gravarConfirmacao(ctx.estado, doc, n, quem(ctx).id, coleta, ctx.agora, ctx.novoId)
  return json(201, { resultados }, { location: `/api/v1/documents/${doc.id}` })
}

/**
 * LACUNA (proposta nossa): POST /documents/{id}/confirm, uma confirmação para o laudo inteiro. Vale quando todas as
 * páginas já passaram pela leitura; decide cada item em dúvida antes (409 decisoes_pendentes); a data da coleta que não
 * veio como "aceitar" vem no corpo (400 data_coleta_obrigatoria) e fica gravada no cabeçalho do laudo.
 */
export function confirmarLaudo(ctx: Contexto): RespostaDoDuplo {
  const doc = documentoAtivo(ctx, ctx.parametros['documentId'])
  if (!doc || !podeConferirIgnorandoStatus(ctx, doc.id) || doc.status === 'nao_confirmado') return naoEncontrado(ctx)
  const paginas = ctx.estado.paginas.filter((p) => p.documentoId === doc.id)
  if (paginas.length === 0 || paginas.some((p) => p.estado !== 'pronta' && p.estado !== 'falhou')) return naoEncontrado(ctx)
  if (!paginas.some((p) => p.estado === 'pronta' && p.confirmadaEm === null)) return paginaJaConfirmada(ctx)
  if (itensSemDecisao(ctx.estado, doc.id) > 0) {
    return problema(ctx, 409, 'decisoes_pendentes', 'Decida cada item marcado para conferir antes de confirmar.')
  }
  let coleta = doc.cabecalho?.situacao === 'aceitar' ? doc.cabecalho.dataColeta : null
  if (coleta === null) {
    const informada = lerDia(texto(ctx, 'dataColeta'))
    if (informada === null || informada > diaUtc(ctx.agora)) {
      return problema(ctx, 400, 'data_coleta_obrigatoria', 'Informe a data da coleta do laudo.')
    }
    coleta = informada
    if (doc.cabecalho) Object.assign(doc.cabecalho, { dataColeta: informada, situacao: 'aceitar', motivos: [] })
  }
  const resultados = confirmarTodas(ctx.estado, doc, quem(ctx).id, coleta, ctx.agora, ctx.novoId)
  return json(201, { resultados }, { location: `/api/v1/documents/${doc.id}` })
}

/** Na confirmação o back testa "quem enviou" antes de olhar o estado do documento (o nao_confirmado vem depois). */
function podeConferirIgnorandoStatus(ctx: Contexto, documentoId: string): boolean {
  const doc = ctx.estado.documentos.find((d) => d.id === documentoId)
  return doc !== undefined && podeConferir(ctx, { ...doc, status: 'conferido' })
}

/**
 * Resultados que a pessoa enxerga (results_read) e que não foram substituídos (só a mudança da médica depois da
 * família substitui um resultado, LACUNA).
 */
function resultadosVistos(ctx: Contexto): Resultado[] {
  const eu = quem(ctx).id
  return ctx.estado.resultados.filter(
    (r) =>
      r.criancaId === ctx.criancaId &&
      r.substituidoPor === undefined &&
      resultadoVisivel(ctx.estado, eu, r.criancaId, r.documentoId, ctx.agora),
  )
}

/** GET /children/{id}/exams (ExamesDaCrianca.cs): cada exame com o último valor confirmado. */
export function exames(ctx: Contexto): RespostaDoDuplo {
  const porExame = new Map<string, Resultado[]>()
  for (const r of resultadosVistos(ctx)) porExame.set(r.exameId, [...(porExame.get(r.exameId) ?? []), r])
  const itens = [...porExame.keys()].sort().map((codigo) => {
    const lista = porExame.get(codigo) ?? []
    const ultimo = [...lista].sort((a, b) =>
      a.dataColeta !== b.dataColeta ? (a.dataColeta < b.dataColeta ? 1 : -1) : b.confirmadoEm - a.confirmadoEm,
    )[0]
    const exame = exameDoCatalogo(codigo)
    const valor = ultimo ? (exame ? arredondar(ultimo.valor, exame.casasDecimais) : ultimo.valor) : 0
    const pontos = [...lista]
      .sort((a, b) => (a.dataColeta !== b.dataColeta ? (a.dataColeta < b.dataColeta ? -1 : 1) : a.confirmadoEm - b.confirmadoEm))
      .map((r) => ({ dataColeta: r.dataColeta, valor: exame ? arredondar(r.valor, exame.casasDecimais) : r.valor }))
    return {
      exameId: codigo,
      nome: exame?.nome ?? null,
      grupo: exame?.grupo ?? null,
      unidade: exame?.unidadePadrao ?? ultimo?.unidade ?? null,
      ultimo: { valor, dataColeta: ultimo?.dataColeta ?? '' },
      // Desde d4f1cdb (ExamesDaCrianca.cs:12-14); o back da demonstração não manda.
      ...(temODaDev(ctx.config) ? { coletas: lista.length, casasDecimais: exame?.casasDecimais ?? null, pontos } : {}),
    }
  })
  return json(200, { items: itens })
}

/** Os pontos de um exame em ordem de coleta, na unidade padrão, como SerieDoExame.cs monta cada um. */
function serieDe(ctx: Contexto, codigo: string, resultados: readonly Resultado[]): Record<string, unknown> {
  const exame = CATALOGO.find((e) => e.id === codigo) ?? null
  const pontos = resultados
    .filter((r) => r.exameId === codigo)
    .sort((a, b) => (a.dataColeta !== b.dataColeta ? (a.dataColeta < b.dataColeta ? -1 : 1) : a.confirmadoEm - b.confirmadoEm))
    .map((r) => ({
      dataColeta: r.dataColeta,
      valor: exame ? arredondar(r.valor, exame.casasDecimais) : r.valor,
      laboratorio: r.laboratorio,
      referencia: r.referencia,
      documentId: r.documentoId,
      ...camposDoPonto(ctx, r.documentoId),
    }))
  return {
    exameId: codigo,
    nome: exame?.nome ?? null,
    unidade: exame?.unidadePadrao ?? null,
    casasDecimais: exame?.casasDecimais ?? null,
    pontos,
  }
}

/** GET /children/{id}/exams/{code}/series (SerieDoExame.cs): 200 para todo código de até 64 letras, mesmo sem ponto. */
export function serie(ctx: Contexto): RespostaDoDuplo {
  const codigo = ctx.parametros['exameId'] ?? ''
  if (codigo.length < 1 || codigo.length > 64) return naoEncontrado(ctx)
  return json(200, serieDe(ctx, codigo, resultadosVistos(ctx)))
}

/**
 * GET /children/{id}/exams/series?codes=a,b (SerieDoExame.cs, SeriesDoExame, desde d4f1cdb): as séries dos exames com
 * ponto, em ordem de código; sem `codes`, todas. `codes` vazio ou com código de mais de 64 letras: 400.
 */
export function series(ctx: Contexto): RespostaDoDuplo {
  const bruto = ctx.consulta.get('codes')
  const pedidos =
    bruto === null ? null : [...new Set(bruto.split(',').map((c) => c.trim()).filter((c) => c.length > 0))]
  if (pedidos !== null && (pedidos.length === 0 || pedidos.some((c) => c.length > 64))) {
    return problema(ctx, 400, 'dados_invalidos', 'Os códigos dos exames estão fora do formato.')
  }
  const resultados = resultadosVistos(ctx)
  const codigos = [...new Set(resultados.map((r) => r.exameId))]
    .filter((c) => pedidos === null || pedidos.includes(c))
    .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0))
  return json(200, { series: codigos.map((codigo) => serieDe(ctx, codigo, resultados)) })
}

/**
 * Quem enviou o laudo do ponto vem desde d4f1cdb (SerieDoExame.cs:8,29). LACUNA (proposta nossa): de que lado veio e o
 * que quem olha pode fazer com ele.
 */
function camposDoPonto(ctx: Contexto, documentoId: string): Record<string, unknown> {
  const doc = documentoPorId(ctx, documentoId)
  if (!doc || !temODaDev(ctx.config)) return {}
  if (!ctx.config.lacunas) return { enviadoPor: doc.enviadoPor }
  return {
    enviadoPor: doc.enviadoPor,
    origem: doc.origem,
    podeAbrir: paginaLiberada(ctx, doc),
    podeBaixar: podeBaixarDocumento(ctx, doc),
    conferencias: conferenciasDoDocumento(ctx.estado, doc),
  }
}
