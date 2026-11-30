// Exames (GET /children/{id}/exams) e a curva de um exame (GET /children/{id}/exams/{code}/series, e várias de uma vez
// em GET /children/{id}/exams/series). Nada aqui interpreta valor: a referência é o texto impresso em cada laudo.
// Pontos, coletas e `enviadoPor` vêm do back da dev (d4f1cdb); o da demonstração não manda: os pontos do gráfico
// pequeno saem da série de cada exame (`comPontosDaSerie`) e ninguém é "você" no ponto.
import type * as e from '../../../contrato/esquemas.ts'
import type { ExameDaLista, PontoDaSerie, Serie } from '../modelos.ts'
import {
  enviadoPorQuemOlha,
  ladoDoDocumento,
  paginaServida,
  podeAlgo,
  podeSempre,
  quemConferiu,
  quemEnviou,
  semConferenciaDoMedico,
  type ContextoDoAdaptador,
} from './comum.ts'

export function adaptarExame(bruto: e.Exame): ExameDaLista {
  return {
    id: bruto.exameId,
    nome: bruto.nome ?? bruto.exameId,
    grupo: bruto.grupo,
    unidade: bruto.unidade,
    casasDecimais: bruto.casasDecimais ?? null,
    ultimo: { valor: bruto.ultimo.valor, dataColeta: bruto.ultimo.dataColeta },
    coletas: bruto.coletas ?? null,
    pontos: bruto.pontos ? bruto.pontos.map((p) => ({ dataColeta: p.dataColeta, valor: p.valor })) : null,
  }
}

/** Em ordem alfabética, feita na tela: o back ordena pelo código. */
export function adaptarExames(bruto: e.Exames): ExameDaLista[] {
  return bruto.items.map(adaptarExame).sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR'))
}

/**
 * O exame da lista com os pontos tirados da série dele, para o back que não manda os pontos em /exams. Ponto sem valor
 * fica fora, como no gráfico grande. O que o back já mandou (coletas, casas decimais) vale mais que o que se deduz.
 */
export function comPontosDaSerie(exame: ExameDaLista, serie: e.Serie): ExameDaLista {
  const pontos = serie.pontos.filter(comValor).map((p) => ({ dataColeta: p.dataColeta, valor: p.valor }))
  return {
    ...exame,
    casasDecimais: exame.casasDecimais ?? serie.casasDecimais ?? null,
    coletas: exame.coletas ?? pontos.length,
    pontos,
  }
}

export function adaptarPonto(bruto: e.Ponto & { valor: number }, ctx: ContextoDoAdaptador): PontoDaSerie {
  const origem = ladoDoDocumento(bruto.origem)
  const meu = enviadoPorQuemOlha(ctx, bruto.documentId, bruto.enviadoPor, undefined)
  const enviadoPor = quemEnviou(ctx, bruto.enviadoPor ?? null, bruto.origem, meu === true ? true : undefined, false)
  return {
    dataColeta: bruto.dataColeta,
    valor: bruto.valor,
    laboratorio: bruto.laboratorio,
    referencia: bruto.referencia,
    documentId: bruto.documentId,
    enviadoPor,
    origem,
    conferidoPor: quemConferiu(ctx, bruto.conferencias),
    semConferenciaDoMedico: semConferenciaDoMedico(origem, bruto.conferencias),
    // Sem os campos LACUNA (os dois backs vivos), a matriz por tentativa: "não" só quando ela proíbe o perfil, ou dá
    // "só os próprios" e se sabe que o laudo é de outra pessoa. O 404 da página vira "sem papel" na tela.
    podeVerLaudo: bruto.podeAbrir ?? paginaServida(ctx.perfil, meu, false),
    podeBaixar: bruto.podeBaixar ?? (podeSempre(ctx.perfil, 'Baixar') || (meu === true && podeAlgo(ctx.perfil, 'Baixar'))),
  }
}

/** Ponto sem valor fica fora do gráfico, sem levar os outros junto. */
function comValor(ponto: e.Ponto): ponto is e.Ponto & { valor: number } {
  return ponto.valor !== null
}

export function adaptarSerie(bruto: e.Serie, ctx: ContextoDoAdaptador): Serie {
  const pontos = bruto.pontos.filter(comValor)
  const referencias: string[] = []
  for (const p of pontos) if (p.referencia !== null && !referencias.includes(p.referencia)) referencias.push(p.referencia)
  return {
    exameId: bruto.exameId,
    nome: bruto.nome ?? bruto.exameId,
    unidade: bruto.unidade,
    casasDecimais: bruto.casasDecimais,
    pontos: pontos.map((p) => adaptarPonto(p, ctx)),
    referencias,
  }
}

/** Várias séries numa leitura só (desde d4f1cdb), em ordem de código, como o back manda. */
export function adaptarSeries(bruto: e.Series, ctx: ContextoDoAdaptador): Serie[] {
  return bruto.series.map((s) => adaptarSerie(s, ctx))
}
