// Crianças (Modules/Children): minhas crianças, criar histórico, "sobre a criança" e a lacuna "pessoas".
import type { Perfil } from '../../contrato/codigos.ts'
import { concessaoAtiva, nivelNaCrianca, perfilDe, temSelo, usuarioPorId } from '../acesso.ts'
import { validou } from '../conferencia.ts'
import { naoEncontrado, problema, quem, temODaDev, texto, type Contexto } from '../contexto.ts'
import { cabecalho, json, lerFormulario, problemaDoFramework, type RespostaDoDuplo } from '../http.ts'
import type { Concessao, Estado } from '../tipos.ts'
import {
  TAMANHO_DA_PAGINA,
  codificarCursor,
  compararPar,
  decodificarCursor,
  diaUtc,
  instante,
  lerDia,
} from '../util.ts'

const PROVA_MAXIMO = 10 * 1024 * 1024
const SOBRE_MAXIMO = 4000

/**
 * GET /me/children (MinhasCriancas.cs): crianças com acesso ativo e as que a pessoa criou e esperam o time
 * (perfil nulo). Cursor que não se lê é ignorado (o back não devolve cursor_invalido nesta rota).
 */
export function minhasCriancas(ctx: Contexto): RespostaDoDuplo {
  const usuario = quem(ctx)
  const depois = decodificarCursor(ctx.consulta.get('cursor'))
  const ordenadas = [...ctx.estado.criancas].sort((a, b) => compararPar({ ms: a.criadaEm, id: a.id }, { ms: b.criadaEm, id: b.id }))

  const linhas: { ms: number; item: Record<string, unknown> & { childId: string } }[] = []
  for (const crianca of ordenadas) {
    // children_read: quem tem nível na criança ou quem a criou.
    if (nivelNaCrianca(ctx.estado, usuario.id, crianca.id, ctx.agora) === null && crianca.criadaPor !== usuario.id) continue
    const vinculo = ctx.estado.responsaveis.find(
      (r) => r.criancaId === crianca.id && r.usuarioId === usuario.id && r.removidoEm === null,
    )
    const concessao = concessaoAtiva(ctx.estado, usuario.id, crianca.id, ctx.agora)
    if (!vinculo && !concessao) continue
    if (depois && compararPar({ ms: crianca.criadaEm, id: crianca.id }, depois) <= 0) continue
    const perfil = perfilDe(vinculo?.prova === 'aprovado', usuario.tipo, concessao?.nivel ?? null, concessao?.tipo ?? null, false)
    linhas.push({
      ms: crianca.criadaEm,
      item: {
        childId: crianca.id,
        nome: crianca.nome,
        // Desde d4f1cdb (MinhasCriancas.cs:9,56), para todo perfil; o back da demonstração não manda.
        ...(temODaDev(ctx.config) ? { dataNascimento: crianca.nascimento } : {}),
        perfil,
        nivel: perfil === 'responsavel' ? null : (concessao?.nivel ?? null),
        vinculo: vinculo?.prova ?? null,
        ...(ctx.config.lacunas ? { laudosAConferir: laudosAConferir(ctx.estado, usuario.id, crianca.id, perfil) } : {}),
      },
    })
    if (linhas.length > TAMANHO_DA_PAGINA) break
  }

  let proximo: string | null = null
  if (linhas.length > TAMANHO_DA_PAGINA) {
    // Como o back: o instante vem da linha a mais (a 51ª) e o id da última que fica.
    const ultimaLida = linhas[linhas.length - 1]
    linhas.pop()
    const ultima = linhas[linhas.length - 1]
    if (ultimaLida && ultima) proximo = codificarCursor(ultimaLida.ms, ultima.item.childId)
  }
  return json(200, { items: linhas.map((l) => l.item), nextCursor: proximo })
}

/**
 * LACUNA (proposta nossa): laudos que esperam quem pede: os que enviou e ainda aguardam a conferência, e, para o
 * profissional nível tudo, os laudos da família já conferidos por ela que ele ainda não conferiu também.
 */
export function laudosAConferir(estado: Estado, usuarioId: string, criancaId: string, perfil: Perfil | null): number {
  if (perfil === null || perfil === 'escola' || perfil === 'revogado') return 0
  return estado.documentos.filter(
    (d) =>
      d.criancaId === criancaId &&
      ((d.enviadoPor === usuarioId && d.status === 'aguardando_conferencia') ||
        (perfil === 'profissional_tudo' && d.origem === 'familia' && d.status === 'conferido' && !validou(estado, d.id, usuarioId))),
  ).length
}

/** Assinatura do arquivo (Shared/ObjectStorage.cs, FileSignature): PDF, JPEG ou PNG. */
function assinaturaAceita(bytes: Uint8Array): boolean {
  const b = [...bytes.subarray(0, 8)]
  const comeca = (prefixo: number[]) => prefixo.every((valor, i) => b[i] === valor)
  return comeca([0x25, 0x50, 0x44, 0x46, 0x2d]) || comeca([0xff, 0xd8, 0xff]) || comeca([0x89, 0x50, 0x4e, 0x47])
}

/**
 * POST /children (CriarHistorico.cs): formulário com nome, data de nascimento e as duas provas.
 * A criança nasce com quem pediu como responsável pendente; o histórico só vale depois do time aprovar.
 */
export function criarHistorico(ctx: Contexto): RespostaDoDuplo {
  const usuario = quem(ctx)
  if (usuario.tipo === 'revisor') return naoEncontrado(ctx)
  const invalido = (titulo: string) => problema(ctx, 400, 'dados_invalidos', titulo)

  const lido = lerFormulario(ctx.pedido)
  if (lido.tipo === 'nao_e_formulario') return invalido('Envie um formulário com nome, data de nascimento e as duas provas.')
  if (lido.tipo === 'quebrado') return problemaDoFramework(500, ctx.traceId, cabecalho(ctx.pedido, 'accept'))
  const formulario = lido.formulario

  const nome = (formulario.campos.get('nome') ?? []).join(',').trim()
  const nascimento = lerDia((formulario.campos.get('dataNascimento') ?? []).join(','))
  if (
    nome.length < 1 ||
    nome.length > 200 ||
    nascimento === null ||
    nascimento > diaUtc(ctx.agora) ||
    Number(nascimento.slice(0, 4)) < 1900
  ) {
    return invalido('Nome ou data de nascimento fora do formato.')
  }
  for (const campo of ['certidao', 'documentoResponsavel']) {
    const prova = formulario.arquivos.get(campo)?.[0]
    if (!prova || prova.bytes.length === 0 || prova.bytes.length > PROVA_MAXIMO) {
      return invalido('As duas provas são obrigatórias, com até 10 MB cada.')
    }
    if (!assinaturaAceita(prova.bytes)) return invalido('As provas precisam ser PDF, JPEG ou PNG.')
  }

  const id = ctx.novoId()
  ctx.estado.criancas.push({ id, nome, nascimento, criadaPor: usuario.id, criadaEm: ctx.agora })
  ctx.estado.responsaveis.push({ criancaId: id, usuarioId: usuario.id, prova: 'pendente', removidoEm: null, criadoEm: ctx.agora })
  return json(201, { childId: id, vinculo: 'pendente' }, { location: `/api/v1/children/${id}` })
}

/** GET /children/{id}/about (SobreACrianca.cs): a versão mais nova, ou só { conteudo: null }. */
export function sobre(ctx: Contexto): RespostaDoDuplo {
  const versao = ultimaVersaoDoSobre(ctx)
  if (!versao) return json(200, { conteudo: null })
  return json(200, { versaoId: versao.id, conteudo: versao.conteudo, autor: versao.autor, criadoEm: instante(versao.criadoEm) })
}

export function ultimaVersaoDoSobre(ctx: Contexto) {
  return (
    ctx.estado.sobre
      .filter((v) => v.criancaId === ctx.criancaId)
      .sort((a, b) => -compararPar({ ms: a.criadoEm, id: a.id }, { ms: b.criadoEm, id: b.id }))[0] ?? null
  )
}

/** POST /children/{id}/about: versão nova apontando para a anterior; nada se apaga. */
export function gravarSobre(ctx: Contexto): RespostaDoDuplo {
  const conteudo = texto(ctx, 'conteudo')?.trim() ?? ''
  if (conteudo.length < 1 || conteudo.length > SOBRE_MAXIMO) {
    return problema(ctx, 400, 'dados_invalidos', 'O texto precisa ter de 1 a 4000 caracteres.')
  }
  const id = ctx.novoId()
  ctx.estado.sobre.push({ id, criancaId: ctx.criancaId, conteudo, autor: quem(ctx).id, criadoEm: ctx.agora })
  return json(201, { versaoId: id }, { location: `/api/v1/children/${ctx.criancaId}/about` })
}

/**
 * LACUNA: GET /children/{id}/people (ação ResumoECartao, como sugere o relatório do back, seção 11).
 * Responsáveis aprovados e quem tem ou teve concessão. Nome nulo para responsável e visitante; o nível dos outros
 * só vai para a família.
 */
export function pessoas(ctx: Contexto): RespostaDoDuplo {
  const eu = quem(ctx)
  const familia = ctx.acesso.perfil === 'responsavel'
  // Saber quem atende a criança já é dado de saúde: escola, nível essencial e visitante veem só os grupos.
  const veNomes = familia || ctx.acesso.perfil === 'profissional_tudo'
  const { estado, agora, criancaId } = ctx
  const conselho = (usuarioId: string) => (temSelo(estado, usuarioId, agora) ? (usuarioPorId(estado, usuarioId)?.selo?.conselho ?? null) : null)
  const itens: Record<string, unknown>[] = []

  const responsaveis = estado.responsaveis
    .filter((r) => r.criancaId === criancaId && r.prova === 'aprovado')
    .sort((a, b) => a.criadoEm - b.criadoEm)
  for (const r of responsaveis) {
    const usuario = usuarioPorId(estado, r.usuarioId)
    if (!usuario) continue
    itens.push({
      userId: usuario.id,
      nome: null,
      tipoDeConta: usuario.tipo,
      papel: 'responsavel',
      nivel: null,
      conselho: conselho(usuario.id),
      verificado: temSelo(estado, usuario.id, agora),
      ativo: r.removidoEm === null,
      eu: usuario.id === eu.id,
    })
  }

  const porPessoa = new Map<string, Concessao[]>()
  for (const c of [...estado.concessoes].sort((a, b) => a.concedidaEm - b.concedidaEm)) {
    if (c.criancaId !== criancaId || responsaveis.some((r) => r.usuarioId === c.usuarioId)) continue
    porPessoa.set(c.usuarioId, [...(porPessoa.get(c.usuarioId) ?? []), c])
  }
  for (const [usuarioId, concessoes] of porPessoa) {
    const usuario = usuarioPorId(estado, usuarioId)
    const ultima = concessoes[concessoes.length - 1]
    if (!usuario || !ultima) continue
    const ativa = concessaoAtiva(estado, usuarioId, criancaId, agora)
    const vale = ativa ?? ultima
    const papel =
      usuario.tipo === 'escola' || usuario.tipo === 'instrutor'
        ? 'escola'
        : usuario.tipo === 'visitante' || vale.tipo === 'visita'
          ? 'visitante'
          : 'profissional'
    itens.push({
      userId: usuario.id,
      nome: papel === 'visitante' || (!veNomes && usuario.id !== eu.id) ? null : usuario.nome,
      tipoDeConta: usuario.tipo,
      papel,
      nivel: familia ? vale.nivel : null,
      conselho: veNomes || usuario.id === eu.id ? conselho(usuario.id) : null,
      verificado: temSelo(estado, usuario.id, agora),
      ativo: ativa !== null,
      eu: usuario.id === eu.id,
    })
  }
  return json(200, { items: itens })
}
