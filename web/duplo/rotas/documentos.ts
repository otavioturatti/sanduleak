// Documentos (Modules/Documents): enviar, consultar, imagem da página, registro à mão, validação ("conferir também") e,
// desde d4f1cdb, descartar o laudo ainda não confirmado.
import { STATUS_COM_IMAGEM } from '../../contrato/codigos.ts'
import { documentoVisivel, permiteDocumento, permissao, type Acao, type Permissao } from '../acesso.ts'
import { CENARIO_PADRAO, CRIANCA, cenarioPeloArquivo, cenarioPorNome } from '../cenarios.ts'
import { conferenciasDoDocumento, validou } from '../conferencia.ts'
import { ehADemonstracao, naoEncontrado, problema, quem, temODaDev, texto, type Contexto } from '../contexto.ts'
import { arquivo, cabecalho, json, semCorpo, type RespostaDoDuplo } from '../http.ts'
import { ehFinal, imagemDaPagina } from '../motor.ts'
import type { Documento } from '../tipos.ts'
import { diaDeBrasilia, instante, lerDia, uuidV4 } from '../util.ts'

/** 50 MB, o mesmo teto do contrato do motor (EnviarDocumento.MaxBytes). */
export const LAUDO_MAXIMO = 52_428_800
const TIPO_MAXIMO = 100

export function documentoPorId(ctx: Contexto, id: string | undefined): Documento | null {
  return ctx.estado.documentos.find((d) => d.id === id) ?? null
}

/**
 * Documento que a pessoa da sessão enxerga (a política de linha documents_read do back). Inclui o descartado, que
 * continua no banco: descartar de novo dá 409, e o registro à mão dá 409, como no back.
 */
export function documentoVisto(ctx: Contexto, id: string | undefined): Documento | null {
  const documento = documentoPorId(ctx, id)
  return documento && documentoVisivel(ctx.estado, quem(ctx).id, documento, ctx.agora) ? documento : null
}

/** O documento que ainda existe para quem olha: o descartado dá 404 no GET, nas leituras, na decisão e na confirmação. */
export function documentoAtivo(ctx: Contexto, id: string | undefined): Documento | null {
  const documento = documentoVisto(ctx, id)
  return documento && documento.status !== 'descartado' ? documento : null
}

/** A regra da matriz para quem olha, numa ação que não é a da rota (ConsultarDocumento consulta quatro). */
function regraDe(ctx: Contexto, acao: Acao): Permissao {
  return ctx.acesso.perfil === null ? 'nao' : permissao(ctx.acesso.perfil, acao)
}

/**
 * ConfirmationPolicy.CanConfirm: quem enviou, ou o profissional que validou o laudo da família (ConfirmarLeitura é
 * "só os próprios" para todos, menos a escola). Não olha o estado: é o `podeConferir` que o back de d4f1cdb manda.
 */
export function confirmaPelaRegra(ctx: Contexto, documento: Documento): boolean {
  if (regraDe(ctx, 'ConfirmarLeitura') === 'nao') return false
  const eu = quem(ctx).id
  return documento.enviadoPor === eu || validou(ctx.estado, documento.id, eu)
}

/** Quem pode decidir e confirmar agora: a regra, fora do documento não confirmado no prazo (D69) e do descartado. */
export function podeConferir(ctx: Contexto, documento: Documento): boolean {
  if (documento.status === 'nao_confirmado' || documento.status === 'descartado') return false
  return confirmaPelaRegra(ctx, documento)
}

/**
 * A página do laudo (PaginaDoDocumento.cs:61-72, desde d4f1cdb): a família vê tudo; os outros, o que enviaram; o nível
 * tudo ("próprio ou liberado") vê também todo laudo da família, sem liberação; e quem pode confirmar vê. O duplo não
 * tem a liberação da família (D23). O back da demonstração tem a regra de antes: só o que enviou.
 */
export function paginaLiberada(ctx: Contexto, documento: Documento): boolean {
  const regra = regraDe(ctx, 'CopiaLimpa')
  if (regra === 'nao') return false
  if (regra === 'sim' || documento.enviadoPor === quem(ctx).id) return true
  if (ehADemonstracao(ctx.config)) return false
  if (regra === 'proprio_ou_liberado' && documento.origem === 'familia') return true
  return confirmaPelaRegra(ctx, documento)
}

export function podeBaixarDocumento(ctx: Contexto, documento: Documento): boolean {
  const perfil = ctx.acesso.perfil
  return perfil !== null && permiteDocumento(permissao(perfil, 'Baixar'), documento, quem(ctx).id)
}

/** LACUNA: o médico nível tudo ainda pode "Conferir também" este laudo da família, já conferido por ela. */
export function podeConferirTambem(ctx: Contexto, documento: Documento): boolean {
  return (
    ctx.acesso.perfil === 'profissional_tudo' &&
    documento.origem === 'familia' &&
    documento.status === 'conferido' &&
    !validou(ctx.estado, documento.id, quem(ctx).id)
  )
}

/** DescartarDocumento.cs:150: fora de estado final, sem página confirmada e sem entrada na linha do tempo (registro à mão). */
function descartavel(ctx: Contexto, documento: Documento): boolean {
  const { estado } = ctx
  return (
    !ehFinal(documento.status) &&
    !estado.paginas.some((p) => p.documentoId === documento.id && p.confirmadaEm !== null) &&
    !estado.entradas.some((e) => e.documentoId === documento.id)
  )
}

/** DescartarDocumento na matriz (desde d4f1cdb): a família, qualquer documento; os outros, o que enviaram. */
function descartaPelaRegra(ctx: Contexto, documento: Documento): boolean {
  const regra = regraDe(ctx, 'DescartarDocumento')
  return regra === 'sim' || (regra === 'so_proprios' && documento.enviadoPor === quem(ctx).id)
}

/** A miniatura da primeira página, embutida (LACUNA da linha do tempo). Só para quem pode abrir. */
export function miniaturaDe(ctx: Contexto, documento: Documento): string | null {
  if (!(STATUS_COM_IMAGEM as readonly string[]).includes(documento.status) || !paginaLiberada(ctx, documento)) return null
  const nome = imagemDaPagina(documento, 1)
  const imagem = nome === null ? undefined : ctx.imagens[`miniaturas/${nome}`]
  return imagem ? `data:image/png;base64,${Buffer.from(imagem).toString('base64')}` : null
}

/**
 * O que GET /documents/{id} manda além do andamento, na ordem do back. Back da demonstração: nada. Back da dev
 * (ConsultarDocumento.cs:82-91): as bandeiras como ele calcula, sem olhar o estado. Corrigido (lacunas): as bandeiras
 * cruzadas com o estado (só o que a rota aceitaria), mais "conferir também" e as conferências.
 */
export function camposDoDocumento(ctx: Contexto, documento: Documento): Record<string, unknown> {
  if (!temODaDev(ctx.config)) return {}
  const proprio = documento.enviadoPor === quem(ctx).id
  if (!ctx.config.lacunas) {
    const abrir = regraDe(ctx, 'CopiaLimpa')
    const baixar = regraDe(ctx, 'Baixar')
    const confere = confirmaPelaRegra(ctx, documento)
    return {
      origem: documento.origem,
      podeConferir: confere,
      podeAbrir: abrir === 'sim' || (abrir !== 'nao' && proprio) || confere,
      podeBaixar: baixar === 'sim' || (baixar !== 'nao' && proprio),
      podeDescartar: descartaPelaRegra(ctx, documento),
      enviadoPorVoce: proprio,
    }
  }
  return {
    origem: documento.origem,
    // Para a tela, "pode conferir" é ter o que conferir: o laudo lido que espera a conferência de quem olha.
    podeConferir: podeConferir(ctx, documento) && documento.status === 'aguardando_conferencia',
    podeAbrir: paginaLiberada(ctx, documento),
    podeBaixar: podeBaixarDocumento(ctx, documento) && (STATUS_COM_IMAGEM as readonly string[]).includes(documento.status),
    podeDescartar: descartaPelaRegra(ctx, documento) && descartavel(ctx, documento),
    enviadoPorVoce: proprio,
    podeConferirTambem: podeConferirTambem(ctx, documento),
    conferencias: conferenciasDoDocumento(ctx.estado, documento),
    childId: documento.criancaId,
    // A mudança da médica depois da família vale enquanto ela pode "Conferir também" (rotas/exames.ts, decidir).
    podeMudarDepoisDaFamilia: podeConferirTambem(ctx, documento),
  }
}

/**
 * POST /children/{id}/documents (EnviarDocumento.cs): o PDF cru no corpo. Content-Length obrigatório (411) e até
 * 50 MB (413). O motor recebe; só com o protocolo aceito o documento nasce, em "recebido".
 */
export function enviarDocumento(ctx: Contexto): RespostaDoDuplo {
  const declarado = cabecalho(ctx.pedido, 'content-length')
  const tamanho = declarado === undefined || !/^\d+$/.test(declarado.trim()) ? null : Number(declarado)
  if (tamanho === null || tamanho === 0) return problema(ctx, 411, 'tamanho_ausente', 'O envio precisa de Content-Length.')
  if (tamanho > LAUDO_MAXIMO) return problema(ctx, 413, 'grande_demais', 'O arquivo passa de 50 MB.')

  const pedido = ctx.consumirProximoEnvio()
  const nome =
    pedido?.cenario ?? cenarioPeloArquivo(ctx.pedido.corpo, cabecalho(ctx.pedido, 'content-disposition')) ?? CENARIO_PADRAO
  const cenario = cenarioPorNome(nome) ?? cenarioPorNome(CENARIO_PADRAO)
  if (!cenario) throw new Error('cenário padrão ausente')
  if (cenario.erroNoEnvio === 'motor_ocupado') {
    return problema(ctx, 503, 'motor_ocupado', 'O leitor está ocupado. Tente de novo em instantes.')
  }
  if (cenario.erroNoEnvio === 'motor_indisponivel') {
    return problema(ctx, 503, 'motor_indisponivel', 'O leitor está fora do ar. Tente de novo em instantes.')
  }
  if (cenario.erroNoEnvio === 'motor_falhou') return problema(ctx, 502, 'motor_falhou', 'O leitor não aceitou o envio.')

  const id = ctx.novoId()
  const crianca = ctx.estado.criancas.find((c) => c.id === ctx.criancaId)
  ctx.estado.documentos.push(
    novoDocumento({
      id,
      criancaId: ctx.criancaId,
      enviadoPor: quem(ctx).id,
      origem: ctx.acesso.perfil === 'responsavel' ? 'familia' : 'profissional',
      cenario: cenario.nome,
      recusaPedida: pedido?.recusa ?? null,
      enviadoEm: ctx.agora,
      protocolo: uuidV4(ctx.aleatorio),
      // O acervo é todo do Benício: num laudo enviado para outra criança, o nome impresso é o dela.
      pacienteImpresso: crianca && crianca.id !== CRIANCA.childId ? crianca.nome : null,
    }),
  )
  return json(202, { documentId: id, status: 'recebido' }, { location: `/api/v1/documents/${id}` })
}

/** Um documento recém-recebido pelo motor, em "recebido". */
export function novoDocumento(dados: Pick<
  Documento,
  'id' | 'criancaId' | 'enviadoPor' | 'origem' | 'cenario' | 'recusaPedida' | 'enviadoEm' | 'protocolo' | 'pacienteImpresso'
>): Documento {
  return {
    ...dados,
    status: 'recebido',
    recusa: null,
    estadoDoModulo: 'recebido',
    totalDePaginas: null,
    versoes: null,
    atualizadoEm: dados.enviadoEm,
    cabecalho: null,
    dataColetaConfirmada: null,
  }
}

/** GET /documents/{id} (ConsultarDocumento.cs): situação página por página. Descartado: 404. */
export function documento(ctx: Contexto): RespostaDoDuplo {
  const doc = documentoAtivo(ctx, ctx.parametros['documentId'])
  if (!doc) return naoEncontrado(ctx)
  const paginas = ctx.estado.paginas
    .filter((p) => p.documentoId === doc.id)
    .sort((a, b) => a.numero - b.numero)
    .map((p) => ({ numero: p.numero, estado: p.estado, confirmada: p.confirmadaEm !== null }))
  const c = doc.cabecalho
  return json(200, {
    documentId: doc.id,
    status: doc.status,
    recusa: doc.recusa,
    totalDePaginas: doc.totalDePaginas,
    paginas,
    cabecalho: c
      ? { laboratorio: c.laboratorio, dataColeta: c.dataColeta, situacaoDataColeta: c.situacao, dataLiberacao: c.dataLiberacao }
      : null,
    enviadoEm: instante(doc.enviadoEm),
    ...camposDoDocumento(ctx, doc),
  })
}

/**
 * GET /documents/{id}/pages/{n} (PaginaDoDocumento.cs): a imagem da cópia limpa, sem cache, só nos estados com
 * imagem (o descartado não tem), para quem `paginaLiberada` deixa.
 */
export function paginaDoDocumento(ctx: Contexto): RespostaDoDuplo {
  const doc = documentoVisto(ctx, ctx.parametros['documentId'])
  if (!doc || !(STATUS_COM_IMAGEM as readonly string[]).includes(doc.status)) return naoEncontrado(ctx)
  if (!paginaLiberada(ctx, doc)) return naoEncontrado(ctx)
  const nome = imagemDaPagina(doc, Number(ctx.parametros['n']))
  const imagem = nome === null ? undefined : ctx.imagens[nome]
  if (!imagem) return naoEncontrado(ctx)
  return arquivo(imagem, 'image/png', { 'cache-control': 'no-store' })
}

/**
 * POST /documents/{id}/manual (RegistrarManual.cs): o motor não leu nada; quem enviou informa a data (até hoje em
 * Brasília) e o tipo, e nasce a entrada "manual" na linha do tempo. Uma vez só.
 */
export function registrarManual(ctx: Contexto): RespostaDoDuplo {
  const tipo = texto(ctx, 'tipo')?.trim() ?? null
  const data = lerDia(texto(ctx, 'data'))
  if (data === null || data > diaDeBrasilia(ctx.agora) || tipo === null || tipo.length < 1 || tipo.length > TIPO_MAXIMO) {
    return problema(
      ctx,
      400,
      'dados_invalidos',
      'Informe a data (AAAA-MM-DD, até hoje) e o tipo do documento (até 100 caracteres).',
    )
  }
  const eu = quem(ctx).id
  const doc = documentoVisto(ctx, ctx.parametros['documentId'])
  if (!doc || doc.enviadoPor !== eu) return naoEncontrado(ctx)
  const temLeitura = ctx.estado.leituras.some((l) => l.documentoId === doc.id)
  const temEntrada = ctx.estado.entradas.some((e) => e.documentoId === doc.id)
  if (doc.status !== 'sem_leitura_automatica' || temLeitura || temEntrada) {
    return problema(ctx, 409, 'documento_com_leitura', 'Só documento sem leitura automática, e uma vez, recebe registro à mão.')
  }
  ctx.estado.entradas.push({
    id: ctx.novoId(),
    criancaId: ctx.criancaId,
    tipo: 'manual',
    documentoId: doc.id,
    autor: eu,
    criadaEm: ctx.agora,
    dataInformada: data,
    tipoInformado: tipo,
  })
  return json(201, { documentId: doc.id }, { location: `/api/v1/documents/${doc.id}` })
}

/**
 * POST /documents/{id}/validate (Validar/ValidarDocumento.cs, D17): o profissional nível tudo valida o laudo que a
 * família enviou. Outros perfis: 404. Laudo de profissional: 409 documento_de_profissional. Validar de novo não muda
 * nada. Com as lacunas, a validação aparece como a conferência do médico.
 */
export function conferirTambem(ctx: Contexto): RespostaDoDuplo {
  if (ctx.acesso.perfil !== 'profissional_tudo') return naoEncontrado(ctx)
  const doc = documentoPorId(ctx, ctx.parametros['documentId'])
  if (!doc) return naoEncontrado(ctx)
  if (doc.origem !== 'familia') {
    return problema(ctx, 409, 'documento_de_profissional', 'Só documento enviado pela família é validado.')
  }
  const eu = quem(ctx).id
  if (!validou(ctx.estado, doc.id, eu)) ctx.estado.validacoes.push({ documentoId: doc.id, usuarioId: eu, em: ctx.agora })
  return semCorpo(204)
}

/**
 * POST /documents/{id}/discard (Documents/Descartar/DescartarDocumento.cs, desde d4f1cdb; o back da demonstração não
 * tem). A família descarta qualquer documento; os outros, só o que enviaram (senão 404). Estado final (inclusive já
 * descartado), página confirmada ou registro à mão: 409 `pagina_ja_confirmada`. Nada se apaga: o documento vira
 * "descartado" e passa a dar 404 nas outras rotas.
 */
export function descartarLaudo(ctx: Contexto): RespostaDoDuplo {
  const doc = documentoVisto(ctx, ctx.parametros['documentId'])
  if (!doc) return naoEncontrado(ctx)
  if (ctx.acesso.permissao === 'so_proprios' && doc.enviadoPor !== quem(ctx).id) return naoEncontrado(ctx)
  if (!descartavel(ctx, doc)) {
    return problema(ctx, 409, 'pagina_ja_confirmada', 'Esse documento já tem página confirmada, ou registro à mão: não pode ser descartado.')
  }
  doc.status = 'descartado'
  doc.atualizadoEm = ctx.agora
  return semCorpo(204)
}
