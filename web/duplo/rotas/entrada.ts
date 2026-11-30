// Entrada (Modules/Identity): pedir link, confirmar link, confirmar aparelho, código do dia, sair e "quem sou eu".
import { temSelo } from '../acesso.ts'
import { booleano, problema, quem, temODaDev, texto, type Contexto } from '../contexto.ts'
import { cookieApagado, cookieDeSessao, json, semCorpo, type RespostaDoDuplo } from '../http.ts'
import type { Usuario } from '../tipos.ts'
import {
  DIA,
  FORMATO_DO_APARELHO,
  codigoConfere,
  hash,
  hashDoCodigo,
  normalizarCelular,
  normalizarEmail,
  novoCodigo,
  novoToken,
} from '../util.ts'

const VALIDADE_DO_LINK = 15 * 60_000
const PEDIDOS_POR_EMAIL_POR_MINUTO = 5
const DURACAO_DA_SESSAO = 30 * DIA
/** SessionIssuer.DuracaoCompartilhada (desde d4f1cdb): computador de mais de uma pessoa. */
const DURACAO_COMPARTILHADA = 4 * 60 * 60_000
const MAXIMO_DE_TENTATIVAS = 5
const VALIDADE_DO_CODIGO_DO_DIA = 10 * 60_000

// Textos fixos dos avisos (Notifications/Contracts/Templates.cs).
const AVISO_LINK = 'Para entrar no Sanduleak, abra este link em até 15 minutos: {link}'
const AVISO_CODIGO_DE_APARELHO = 'Seu código do Sanduleak: {codigo}. Vale por 10 minutos.'
const AVISO_CODIGO_DO_DIA = 'Seu código do Sanduleak para baixar arquivos: {codigo}. Vale por 10 minutos.'

/** POST /auth/link (PedirLink.cs): 202 exista ou não a conta; o link vai por e-mail com o token no fragmento. */
export function pedirLink(ctx: Contexto): RespostaDoDuplo {
  const email = normalizarEmail(texto(ctx, 'email'))
  const celular = normalizarCelular(texto(ctx, 'celular'))
  if (email === null || celular === null) {
    return problema(ctx, 400, 'dados_invalidos', 'E-mail ou celular fora do formato.')
  }
  let recentes = 0
  for (const token of ctx.estado.tokens.values()) if (token.email === email && token.criadoEm > ctx.agora - 60_000) recentes++
  if (recentes >= PEDIDOS_POR_EMAIL_POR_MINUTO) return semCorpo(202)

  const token = novoToken(ctx.aleatorio)
  ctx.estado.tokens.set(hash(token), {
    hash: hash(token),
    email,
    celular,
    criadoEm: ctx.agora,
    venceEm: ctx.agora + VALIDADE_DO_LINK,
    usadoEm: null,
  })
  const link = `${ctx.config.origem.replace(/\/+$/, '')}/entrar#t=${token}`
  ctx.avisar('email', email, AVISO_LINK.replace('{link}', link))
  return semCorpo(202)
}

function linkInvalido(ctx: Contexto): RespostaDoDuplo {
  return problema(ctx, 400, 'link_invalido', 'Link inválido, usado ou vencido. Peça outro.')
}

function usuarioPorEmail(ctx: Contexto, email: string): Usuario | null {
  return ctx.estado.usuarios.find((u) => u.email === email) ?? null
}

/** SessionIssuer.FindOrCreateUserAsync: a conta do e-mail; na primeira entrada, nasce como responsável. */
function acharOuCriarUsuario(ctx: Contexto, email: string, celular: string): Usuario {
  const existente = usuarioPorEmail(ctx, email)
  if (existente) return existente
  const novo: Usuario = { id: ctx.novoId(), tipo: 'responsavel', nome: null, email, celular, criadoEm: ctx.agora, selo: null }
  ctx.estado.usuarios.push(novo)
  return novo
}

/**
 * SessionIssuer.IssueAsync: sessão de 30 dias (4 horas em aparelho compartilhado), aparelho confiável (também o
 * compartilhado, como no back) e o cookie. Também abre a de /__duplo/entrar.
 */
export function abrirSessao(ctx: Contexto, usuario: Usuario, aparelho: string, compartilhado = false): RespostaDoDuplo {
  const token = novoToken(ctx.aleatorio)
  const venceEm = ctx.agora + (compartilhado ? DURACAO_COMPARTILHADA : DURACAO_DA_SESSAO)
  ctx.estado.sessoes.set(hash(token), {
    hash: hash(token),
    usuarioId: usuario.id,
    aparelho,
    criadaEm: ctx.agora,
    venceEm,
    revogadaEm: null,
    confirmacaoForteEm: null,
    compartilhada: compartilhado,
  })
  const conhecido = ctx.estado.aparelhos.find((a) => a.usuarioId === usuario.id && a.aparelho === aparelho)
  if (conhecido) conhecido.confiavelEm ??= ctx.agora
  else ctx.estado.aparelhos.push({ usuarioId: usuario.id, aparelho, confiavelEm: ctx.agora })
  return semCorpo(204, { 'set-cookie': cookieDeSessao(token, venceEm, ctx.config.cookieSeguro) })
}

/**
 * POST /auth/link/confirm (ConfirmarLink.cs). Aparelho confiável: consome o link e abre a sessão (204).
 * Aparelho novo: o link continua valendo e um código vai por SMS (202). No máximo 3 aparelhos por link,
 * um código por link e aparelho; pedir de novo não gera outro código.
 */
export function confirmarLink(ctx: Contexto): RespostaDoDuplo {
  const token = texto(ctx, 'token')
  const aparelho = texto(ctx, 'deviceId')
  if (!token || aparelho === null || !FORMATO_DO_APARELHO.test(aparelho)) return linkInvalido(ctx)

  const guardado = ctx.estado.tokens.get(hash(token))
  if (!guardado || guardado.usadoEm !== null || guardado.venceEm <= ctx.agora) return linkInvalido(ctx)
  const existente = usuarioPorEmail(ctx, guardado.email)
  const celular = existente?.celular ?? guardado.celular
  const confiavel =
    existente !== null &&
    ctx.estado.aparelhos.some((a) => a.usuarioId === existente.id && a.aparelho === aparelho && a.confiavelEm !== null)
  if (confiavel) {
    guardado.usadoEm = ctx.agora
    return abrirSessao(ctx, acharOuCriarUsuario(ctx, guardado.email, celular), aparelho, compartilhado(ctx))
  }

  const doLink = ctx.estado.codigosDeAparelho.filter((c) => c.tokenHash === guardado.hash)
  if (doLink.length < 3 && !doLink.some((c) => c.aparelho === aparelho)) {
    const codigo = novoCodigo(ctx.aleatorio)
    ctx.estado.codigosDeAparelho.push({
      tokenHash: guardado.hash,
      aparelho,
      codigoHash: hashDoCodigo(token, codigo),
      venceEm: guardado.venceEm,
      tentativas: 0,
      usadoEm: null,
      criadoEm: ctx.agora,
    })
    ctx.avisar('sms', celular, AVISO_CODIGO_DE_APARELHO.replace('{codigo}', codigo))
  }
  return json(202, { precisaCodigo: true, canal: 'sms' })
}

/** `dispositivoCompartilhado` do corpo (desde d4f1cdb). O back da demonstração não lê o campo: sessão de 30 dias. */
function compartilhado(ctx: Contexto): boolean {
  return temODaDev(ctx.config) && booleano(ctx, 'dispositivoCompartilhado') === true
}

function codigoInvalido(ctx: Contexto, titulo: string): RespostaDoDuplo {
  return problema(ctx, 400, 'codigo_invalido', titulo)
}

/** POST /auth/device/confirm (ConfirmarAparelho.cs): 5 tentativas; certo, consome o link e abre a sessão. */
export function confirmarAparelho(ctx: Contexto): RespostaDoDuplo {
  const token = texto(ctx, 'token')
  const aparelho = texto(ctx, 'deviceId')
  if (!token || aparelho === null || !FORMATO_DO_APARELHO.test(aparelho)) return linkInvalido(ctx)

  const tokenHash = hash(token)
  const codigo = ctx.estado.codigosDeAparelho.find(
    (c) => c.tokenHash === tokenHash && c.aparelho === aparelho && c.usadoEm === null && c.venceEm > ctx.agora,
  )
  const titulo = 'Código inválido ou vencido. Peça outro link.'
  if (!codigo || codigo.tentativas >= MAXIMO_DE_TENTATIVAS) return codigoInvalido(ctx, titulo)
  if (!codigoConfere(token, ctx.corpo['codigo'], codigo.codigoHash)) {
    codigo.tentativas++
    return codigoInvalido(ctx, titulo)
  }

  const guardado = ctx.estado.tokens.get(tokenHash)
  if (!guardado || guardado.usadoEm !== null || guardado.venceEm <= ctx.agora) return linkInvalido(ctx)
  guardado.usadoEm = ctx.agora
  codigo.usadoEm = ctx.agora
  return abrirSessao(ctx, acharOuCriarUsuario(ctx, guardado.email, guardado.celular), aparelho, compartilhado(ctx))
}

/**
 * POST /auth/step-up (CodigoDoDia.cs). Sem código (corpo {}): manda o código do dia por SMS (202).
 * Com código: confere e grava a confirmação forte na sessão, que vale até o fim do dia em Brasília (204).
 */
export function codigoDoDia(ctx: Contexto): RespostaDoDuplo {
  const usuario = quem(ctx)
  const sessao = ctx.sessao
  const segredo = ctx.tokenDaSessao
  if (!sessao || segredo === null) throw new Error('código do dia sem sessão')
  const informado = texto(ctx, 'codigo')

  if (!informado) {
    const codigo = novoCodigo(ctx.aleatorio)
    ctx.estado.codigosDoDia.set(sessao.hash, {
      sessaoHash: sessao.hash,
      codigoHash: hashDoCodigo(segredo, codigo),
      venceEm: ctx.agora + VALIDADE_DO_CODIGO_DO_DIA,
      tentativas: 0,
    })
    ctx.avisar('sms', usuario.celular, AVISO_CODIGO_DO_DIA.replace('{codigo}', codigo))
    return semCorpo(202)
  }

  const titulo = 'Código inválido ou vencido. Peça outro.'
  const guardado = ctx.estado.codigosDoDia.get(sessao.hash)
  if (!guardado || guardado.venceEm <= ctx.agora || guardado.tentativas >= MAXIMO_DE_TENTATIVAS) {
    return codigoInvalido(ctx, titulo)
  }
  if (!codigoConfere(segredo, informado, guardado.codigoHash)) {
    guardado.tentativas++
    return codigoInvalido(ctx, titulo)
  }
  ctx.estado.codigosDoDia.delete(sessao.hash)
  sessao.confirmacaoForteEm = ctx.agora
  return semCorpo(204)
}

/** POST /auth/logout (Sair.cs): derruba a sessão e apaga o cookie. */
export function sair(ctx: Contexto): RespostaDoDuplo {
  if (ctx.sessao && ctx.sessao.revogadaEm === null) ctx.sessao.revogadaEm = ctx.agora
  return semCorpo(204, { 'set-cookie': cookieApagado(ctx.config.cookieSeguro) })
}

/** GET /me (QuemSouEu.cs, desde d4f1cdb): id, tipo de conta, nome da conta e selo. O back da demonstração não tem. */
export function eu(ctx: Contexto): RespostaDoDuplo {
  const usuario = quem(ctx)
  return json(200, {
    userId: usuario.id,
    tipoDeConta: usuario.tipo,
    nome: usuario.nome,
    verificado: temSelo(ctx.estado, usuario.id, ctx.agora),
  })
}
