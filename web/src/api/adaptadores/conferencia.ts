// A conferência de um laudo (GET /documents/{id}/readings), para a tela de conferir.
// As regras de cada item (que decisões o back aceita, o que entra na curva) são as de src/dominio/envio/conferencia.ts.
//
// A unidade guardada: o back da demonstração (origin/arthur-correcoes-back, R4-1 corrigido) manda `unidadePadrao` em
// todo item, a do catálogo; o da dev (d4f1cdb) manda o `std_unit` cru, nulo no item que o leitor não converteu, e mesmo
// assim exige essa unidade em "corrigido". Para esse caso, quem chama passa `unidadesDoCatalogo` (a unidade de cada
// exame, tirada da série dele: GET /children/{id}/exams/{code}/series responde a unidade padrão do catálogo atual).
import type * as e from '../../../contrato/esquemas.ts'
import {
  decisaoQueVale,
  decisoesPossiveis,
  emDuvida,
  faltaDecidir,
  precisaInformarDataDaColeta,
  problemaDaDataInformada,
  proximoSemDecisao,
  unidadeImpressaDifere,
  valorQueEntra,
} from '../../dominio/envio/conferencia.ts'
import type { Conferencia, ItemDaConferencia, PaginaDaConferencia, PendenciaDoLaudo } from '../modelos.ts'
import { contextoVazio, ehVoce, pessoaPorId, type ContextoDoAdaptador } from './comum.ts'

/** A unidade padrão de cada exame (pelo código), para o item que veio sem `unidadePadrao`. */
export type UnidadesDoCatalogo = Readonly<Record<string, string>>

/**
 * Em que unidade o valor do item fica em Exames: a que o back mandou no item; sem ela, a do catálogo para o exame
 * reconhecido. Nula: desconhecida (item sem exame, ou catálogo que não respondeu), e a tela não aceita a correção.
 */
export function unidadeGuardadaDe(
  leitura: Pick<e.Leitura, 'unidadePadrao' | 'exameId'>,
  unidadesDoCatalogo: UnidadesDoCatalogo = {},
): string | null {
  if (leitura.unidadePadrao !== null) return leitura.unidadePadrao
  return leitura.exameId === null ? null : (unidadesDoCatalogo[leitura.exameId] ?? null)
}

/** Os exames reconhecidos de itens ainda decidíveis que vieram sem a unidade guardada (os que pedem o catálogo). */
export function examesSemUnidade(bruto: e.Leituras): string[] {
  const codigos = new Set<string>()
  for (const pagina of bruto.paginas) {
    if (pagina.confirmada) continue
    for (const item of pagina.itens) if (item.exameId !== null && item.unidadePadrao === null) codigos.add(item.exameId)
  }
  return [...codigos]
}

/**
 * O fator do papel: o que o back corrigido manda; nos outros, 1 quando a unidade impressa é a mesma em que o valor é
 * guardado, e desconhecido quando não é (a pessoa então digita já na unidade guardada, que é a que o back exige).
 */
function fatorDoPapel(leitura: e.Leitura, unidadeGuardada: string | null): number | null {
  if (leitura.fatorDoPapel !== undefined) return leitura.fatorDoPapel
  if (unidadeGuardada === null) return null
  return unidadeImpressaDifere(leitura, unidadeGuardada) ? null : 1
}

/** Quem guardou a decisão (LACUNA): "você" pela comparação com quem usa; o nome, pela lista de pessoas. */
function quemDecidiu(ctx: ContextoDoAdaptador, id: string | null | undefined): ItemDaConferencia['decididaPor'] {
  if (id === null || id === undefined) return null
  const voce = ehVoce(ctx, id)
  return { id, ehVoce: voce, nome: pessoaPorId(ctx, id)?.nome ?? (voce ? ctx.eu.nome : null) }
}

export function adaptarItem(
  leitura: e.Leitura,
  pagina: number,
  ctx: ContextoDoAdaptador = contextoVazio(),
  unidadesDoCatalogo: UnidadesDoCatalogo = {},
): ItemDaConferencia {
  const unidadeGuardada = unidadeGuardadaDe(leitura, unidadesDoCatalogo)
  const fator = fatorDoPapel(leitura, unidadeGuardada)
  return {
    id: leitura.readingId,
    pagina,
    ordem: leitura.ordem,
    nome: leitura.exameNome ?? leitura.impresso.exame ?? leitura.exameId ?? '',
    nomeReconhecido: leitura.exameId !== null,
    impresso: { ...leitura.impresso },
    valorLido: leitura.valor,
    unidadeLida: leitura.unidade,
    emDuvida: emDuvida(leitura),
    motivos: [...leitura.motivos],
    decisoesPossiveis: decisoesPossiveis(leitura),
    decisao: leitura.decisao,
    valorCorrigido: leitura.valorCorrigido,
    faltaDecidir: faltaDecidir(leitura),
    valorQueEntra: valorQueEntra(leitura),
    unidadeGuardada,
    unidadeDoCampo: fator !== null ? (leitura.impresso.unidade ?? unidadeGuardada) : unidadeGuardada,
    fatorDoPapel: fator,
    casasDecimais: leitura.casasDecimais ?? null,
    decididaPor: quemDecidiu(ctx, leitura.decididaPor),
  }
}

function semGrafico(leitura: e.Leitura): boolean {
  return leitura.exameId === null || decisaoQueVale(leitura) === 'nao_e_exame'
}

export function adaptarConferencia(
  documentId: string,
  bruto: e.Leituras,
  ctx: ContextoDoAdaptador = contextoVazio(),
  unidadesDoCatalogo: UnidadesDoCatalogo = {},
): Conferencia {
  const paginas: PaginaDaConferencia[] = bruto.paginas.map((p) => {
    const itens = p.itens.map((l) => adaptarItem(l, p.numero, ctx, unidadesDoCatalogo))
    return {
      numero: p.numero,
      estado: p.estado,
      confirmada: p.confirmada,
      emDuvida: itens.filter((i) => i.emDuvida),
      semDuvida: itens.filter((i) => !i.emDuvida),
      faltamDecidir: p.confirmada ? 0 : itens.filter((i) => i.faltaDecidir).length,
    }
  })
  const todas = bruto.paginas.flatMap((p) => p.itens)
  const todasConfirmadas = bruto.paginas.length > 0 && bruto.paginas.every((p) => p.confirmada || p.estado === 'falhou')
  return {
    documentId,
    paginas,
    emDuvida: paginas.flatMap((p) => p.emDuvida),
    faltamDecidir: paginas.reduce((soma, p) => soma + p.faltamDecidir, 0),
    daVez: (() => {
      const proximo = proximoSemDecisao(bruto)
      return proximo === null ? null : { pagina: proximo.pagina, itemId: proximo.readingId }
    })(),
    dataDaColeta: {
      lida: bruto.dataColeta?.valor ?? null,
      situacao: bruto.dataColeta?.situacao === 'aceitar' || bruto.dataColeta?.situacao === 'confirmar' ? bruto.dataColeta.situacao : null,
      motivos: [...(bruto.dataColeta?.motivos ?? [])],
      precisaInformar: !todasConfirmadas && precisaInformarDataDaColeta(bruto),
    },
    nomeConfere: bruto.nomeConfere,
    leituraTerminada: bruto.paginas.length > 0 && bruto.paginas.every((p) => p.estado === 'pronta' || p.estado === 'falhou'),
    totalDeValores: todas.length,
    valoresQueEntram: todas.filter((l) => valorQueEntra(l) !== null).length,
    valoresSemGrafico: todas.filter(semGrafico).length,
  }
}

/**
 * O valor a mandar em "corrigido", a partir do número que a pessoa digitou no campo (na unidade do campo).
 * Nulo: a unidade em que o valor é guardado é desconhecida, e a tela não deve aceitar a correção sem dizer isso.
 * É só a conta da unidade (por exemplo 323 x10³/µL vira 323.000 /mm³); nada sobre o valor.
 */
export function valorParaGuardar(item: Pick<ItemDaConferencia, 'fatorDoPapel' | 'unidadeGuardada'>, digitado: number): number | null {
  if (item.fatorDoPapel !== null) return Number((digitado * item.fatorDoPapel).toPrecision(12))
  return item.unidadeGuardada === null ? null : digitado
}

/**
 * O que falta para confirmar o laudo inteiro, na ordem em que o back recusaria. Lista vazia: pode confirmar.
 * `dataInformada` é a data que a pessoa escreveu (quando a conferência pede); `hojeUtc`, o dia de hoje em UTC.
 */
export function faltaParaConfirmarOLaudo(
  conferencia: Conferencia,
  dataInformada: string | null | undefined,
  hojeUtc: string,
): PendenciaDoLaudo[] {
  if (!conferencia.leituraTerminada) return [{ tipo: 'leitura_em_andamento' }]
  const faltam: PendenciaDoLaudo[] = []
  const semDecisao = conferencia.paginas.filter((p) => !p.confirmada).flatMap((p) => p.emDuvida.filter((i) => i.faltaDecidir))
  if (semDecisao.length > 0) faltam.push({ tipo: 'decisoes', itens: semDecisao.map((i) => i.id) })
  if (conferencia.dataDaColeta.precisaInformar) {
    const problema = problemaDaDataInformada(dataInformada, hojeUtc)
    if (problema !== null) faltam.push({ tipo: 'data_da_coleta', problema })
  }
  return faltam
}
