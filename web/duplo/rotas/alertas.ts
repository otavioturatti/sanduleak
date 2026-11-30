// Alertas e escola (Modules/Alerts/Alertas.cs e Modules/School): ler alertas, marcar ciente, visão da escola e
// observação. Os cortes de cada lista repetem a consulta do back e as políticas de linha do banco.
import { ehEscola, ehVisitante, nivelNaCrianca, temSelo } from '../acesso.ts'
import { naoEncontrado, problema, quem, texto, type Contexto } from '../contexto.ts'
import { json, semCorpo, type RespostaDoDuplo } from '../http.ts'
import type { Alerta } from '../tipos.ts'
import { compararPar, instante } from '../util.ts'
import { ultimaVersaoDoSobre } from './criancas.ts'

const MAXIMO_DE_ITENS = 200
const TEMA_MAXIMO = 100
const TEXTO_MAXIMO = 1000

function recebe(ctx: Contexto, alerta: Alerta, usuarioId: string): boolean {
  return ctx.estado.destinatarios.some((d) => d.alertaId === alerta.id && d.usuarioId === usuarioId)
}

function lido(ctx: Contexto, alerta: Alerta, usuarioId: string): boolean {
  return !ctx.estado.destinatarios.some((d) => d.alertaId === alerta.id && d.usuarioId === usuarioId && d.cienteEm === null)
}

/** LACUNA (proposta nossa): a hora do ciente de quem pede, na própria rota da escola. */
function cienteDe(ctx: Contexto, alerta: Alerta, usuarioId: string): string | null {
  const linha = ctx.estado.destinatarios.find((d) => d.alertaId === alerta.id && d.usuarioId === usuarioId)
  return linha?.cienteEm == null ? null : instante(linha.cienteEm)
}

/** alerts_read: autor, família, visitante ou destinatário. */
function alertaVisivel(ctx: Contexto, alerta: Alerta, usuarioId: string): boolean {
  return (
    alerta.autor === usuarioId ||
    nivelNaCrianca(ctx.estado, usuarioId, alerta.criancaId, ctx.agora) === 'guardian' ||
    ehVisitante(ctx.estado, usuarioId, alerta.criancaId, ctx.agora) ||
    recebe(ctx, alerta, usuarioId)
  )
}

/** Não lidos primeiro, depois do mais novo para o mais antigo. */
function ordenarAlertas(ctx: Contexto, lista: Alerta[], usuarioId: string): Alerta[] {
  return [...lista]
    .sort((a, b) => {
      const la = lido(ctx, a, usuarioId)
      const lb = lido(ctx, b, usuarioId)
      if (la !== lb) return la ? 1 : -1
      return -compararPar({ ms: a.criadoEm, id: a.id }, { ms: b.criadoEm, id: b.id })
    })
    .slice(0, MAXIMO_DE_ITENS)
}

/** GET /children/{id}/alerts: a família e o visitante leem todos; os outros, os que escreveram ou receberam. */
export function alertas(ctx: Contexto): RespostaDoDuplo {
  const eu = quem(ctx).id
  const todos = ctx.acesso.permissao === 'sim'
  const familia = nivelNaCrianca(ctx.estado, eu, ctx.criancaId, ctx.agora) === 'guardian'
  const visitante = ehVisitante(ctx.estado, eu, ctx.criancaId, ctx.agora)
  const lista = ctx.estado.alertas.filter(
    (a) => a.criancaId === ctx.criancaId && (todos || a.autor === eu || recebe(ctx, a, eu)) && alertaVisivel(ctx, a, eu),
  )
  const items = ordenarAlertas(ctx, lista, eu).map((a) => ({
    alertId: a.id,
    texto: a.texto,
    origem: a.origem,
    autor: a.autor,
    verificado: temSelo(ctx.estado, a.autor, ctx.agora),
    criadoEm: instante(a.criadoEm),
    encerradoEm: a.encerradoEm === null ? null : instante(a.encerradoEm),
    lido: lido(ctx, a, eu),
    // recipients_read: autor e família veem todas as linhas; os outros, a própria.
    destinatarios: ctx.estado.destinatarios
      .filter((d) => d.alertaId === a.id && (d.usuarioId === eu || d.autor === eu || familia || visitante))
      .sort((x, y) => (x.usuarioId < y.usuarioId ? -1 : x.usuarioId > y.usuarioId ? 1 : 0))
      .map((d) => ({ userId: d.usuarioId, cienteEm: d.cienteEm === null ? null : instante(d.cienteEm) })),
  }))
  return json(200, { items })
}

/** POST /alerts/{id}/ack: o destinatário marca ciente (uma vez vale). Quem não é destinatário: 404. */
export function ciente(ctx: Contexto): RespostaDoDuplo {
  const eu = quem(ctx).id
  const linha = ctx.estado.destinatarios.find((d) => d.alertaId === ctx.parametros['alertId'] && d.usuarioId === eu)
  if (!linha) return naoEncontrado(ctx)
  linha.cienteEm ??= ctx.agora
  return semCorpo(204)
}

/**
 * GET /children/{id}/school (VisaoEssencial.cs): o cartão "sobre", os alertas abertos que a pessoa escreveu ou
 * recebeu (a família, todos) e as observações (a escola vê as suas; a família, todas). Nada de exame.
 */
export function visaoDaEscola(ctx: Contexto): RespostaDoDuplo {
  const eu = quem(ctx).id
  const todos = ctx.acesso.perfil === 'responsavel'
  const versao = ultimaVersaoDoSobre(ctx)
  const abertos = ctx.estado.alertas.filter(
    (a) =>
      a.criancaId === ctx.criancaId &&
      a.encerradoEm === null &&
      (todos || a.autor === eu || recebe(ctx, a, eu)) &&
      alertaVisivel(ctx, a, eu),
  )
  const nivel = nivelNaCrianca(ctx.estado, eu, ctx.criancaId, ctx.agora)
  const observacoes = ctx.estado.observacoes
    .filter(
      (o) =>
        o.criancaId === ctx.criancaId &&
        (todos || o.autor === eu) &&
        (nivel === 'guardian' || (o.autor === eu && ehEscola(ctx.estado, eu) && nivel !== null)),
    )
    .sort((a, b) => -compararPar({ ms: a.criadaEm, id: a.id }, { ms: b.criadaEm, id: b.id }))
    .slice(0, MAXIMO_DE_ITENS)
  return json(200, {
    sobre: versao ? { conteudo: versao.conteudo, criadoEm: instante(versao.criadoEm) } : null,
    alertas: ordenarAlertas(ctx, abertos, eu).map((a) => ({
      alertId: a.id,
      texto: a.texto,
      origem: a.origem,
      criadoEm: instante(a.criadoEm),
      lido: lido(ctx, a, eu),
      ...(ctx.config.lacunas ? { cienteEm: cienteDe(ctx, a, eu) } : {}),
    })),
    observacoes: observacoes.map((o) => ({
      observacaoId: o.id,
      tema: o.tema,
      texto: o.texto,
      autor: o.autor,
      criadoEm: instante(o.criadaEm),
    })),
  })
}

/** POST /children/{id}/observations (EscreverObservacao.cs): só a escola; tema até 100, texto até 1000. */
export function escreverObservacao(ctx: Contexto): RespostaDoDuplo {
  const tema = texto(ctx, 'tema')?.trim() ?? ''
  const corpo = texto(ctx, 'texto')?.trim() ?? ''
  if (tema.length < 1 || tema.length > TEMA_MAXIMO || corpo.length < 1 || corpo.length > TEXTO_MAXIMO) {
    return problema(ctx, 400, 'dados_invalidos', 'Informe o tema (até 100 caracteres) e o texto (até 1000 caracteres).')
  }
  const id = ctx.novoId()
  ctx.estado.observacoes.push({ id, criancaId: ctx.criancaId, autor: quem(ctx).id, tema, texto: corpo, criadaEm: ctx.agora })
  return json(201, { observacaoId: id }, { location: `/api/v1/children/${ctx.criancaId}/school` })
}
