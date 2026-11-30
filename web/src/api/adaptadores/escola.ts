// Sobre a criança, avisos, observações e a visão da escola. Escola nunca recebe exame, e nada aqui fala de exame.
import type * as e from '../../../contrato/esquemas.ts'
import type { Aviso, LinhaDoSobre, Observacao, SobreACrianca, VisaoDaEscola } from '../modelos.ts'
import { ehVoce, pessoaPorId, quemEnviou, type ContextoDoAdaptador } from './comum.ts'

/** Título de no máximo 60 letras antes dos dois-pontos; mais que isso é frase, não título. */
const TITULO = /^([^:]{1,60}):\s*(.*)$/

function semAcento(texto: string): string {
  return texto.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()
}

/**
 * O cartão é um texto livre. Convenção provisória do front (maquete 30-linha-do-tempo, sobre-editar-c): cada linha
 * "Título: texto" vira título e texto; linha sem dois-pontos fica como foi escrita; linha com título e sem texto
 * não aparece; nada é inferido.
 */
export function separarLinhas(texto: string | null): LinhaDoSobre[] {
  if (texto === null) return []
  const linhas: LinhaDoSobre[] = []
  for (const bruta of texto.split(/\r?\n/)) {
    const linha = bruta.trim()
    if (linha === '') continue
    const achado = TITULO.exec(linha)
    if (!achado) {
      linhas.push({ titulo: null, texto: linha, ehCrise: false })
      continue
    }
    const titulo = (achado[1] ?? '').trim()
    const resto = (achado[2] ?? '').trim()
    if (resto === '') continue
    linhas.push({ titulo, texto: resto, ehCrise: semAcento(titulo).includes('crise') })
  }
  return linhas
}

export function adaptarSobre(bruto: e.SobreACrianca): SobreACrianca {
  return {
    texto: bruto.conteudo,
    linhas: separarLinhas(bruto.conteudo),
    escritoEm: bruto.criadoEm ?? null,
    versaoId: bruto.versaoId ?? null,
  }
}

export function adaptarAvisos(bruto: e.Alertas, ctx: ContextoDoAdaptador): Aviso[] {
  return bruto.items.map((a) => {
    // Quem não é família nem autor recebe só a própria linha de destinatário: sem "quem sou eu", ela é a única.
    const minha =
      a.destinatarios.find((d) => ehVoce(ctx, d.userId)) ??
      (ctx.eu.id === null && a.destinatarios.length === 1 && ctx.perfil !== 'responsavel' ? a.destinatarios[0] : undefined)
    return {
      id: a.alertId,
      texto: a.texto,
      origem: a.origem,
      autor: quemEnviou(ctx, a.autor, a.origem, undefined, a.verificado),
      criadoEm: a.criadoEm,
      encerradoEm: a.encerradoEm,
      lido: a.lido,
      cienteEm: minha?.cienteEm ?? null,
      podeMarcarCiente: !a.lido && a.encerradoEm === null && (minha !== undefined || ctx.eu.id === null),
    }
  })
}

function adaptarObservacao(o: e.VisaoDaEscola['observacoes'][number], ctx: ContextoDoAdaptador): Observacao {
  // Sem "quem sou eu": a escola só recebe as que ela escreveu, e a família nenhuma é dela.
  const daMinhaConta = ctx.eu.id !== null ? ehVoce(ctx, o.autor) : ctx.perfil === 'escola'
  return {
    id: o.observacaoId,
    tema: o.tema,
    texto: o.texto,
    criadaEm: o.criadoEm,
    autorId: o.autor,
    daMinhaConta,
    autorNome: pessoaPorId(ctx, o.autor)?.nome ?? (daMinhaConta ? ctx.eu.nome : null),
  }
}

export function adaptarObservacoes(bruto: e.VisaoDaEscola, ctx: ContextoDoAdaptador): Observacao[] {
  return bruto.observacoes.map((o) => adaptarObservacao(o, ctx))
}

export function adaptarVisaoDaEscola(bruto: e.VisaoDaEscola, ctx: ContextoDoAdaptador): VisaoDaEscola {
  return {
    sobre: {
      texto: bruto.sobre?.conteudo ?? null,
      linhas: separarLinhas(bruto.sobre?.conteudo ?? null),
      escritoEm: bruto.sobre?.criadoEm ?? null,
      versaoId: null,
    },
    avisos: bruto.alertas.map((a) => ({
      id: a.alertId,
      texto: a.texto,
      origem: a.origem,
      autor: null,
      criadoEm: a.criadoEm,
      encerradoEm: null,
      lido: a.lido,
      cienteEm: a.cienteEm ?? null,
      podeMarcarCiente: !a.lido,
    })),
    observacoes: adaptarObservacoes(bruto, ctx),
  }
}
