// Downloads (Modules/Downloads): a cópia limpa de um documento e a linha do tempo em PDF.
// O núcleo já passou pelo filtro de criança (404) e pelo código do dia (403 codigo_do_dia) antes de chegar aqui.
import { usuarioPorId, temSelo } from '../acesso.ts'
import { naoEncontrado, quem, type Contexto } from '../contexto.ts'
import { anexo, arquivo, type RespostaDoDuplo } from '../http.ts'
import { escreverPdf } from '../pdf.ts'
import { dataHoraDeBrasilia, diaBrasileiro, guidN } from '../util.ts'
import { documentoVisto } from './documentos.ts'
import { linhasVisiveis } from './linha.ts'

const COM_COPIA = ['aguardando_leitura', 'lendo', 'aguardando_conferencia', 'sem_leitura_automatica', 'conferido', 'nao_confirmado']

/**
 * GET /documents/{id}/download (BaixarCopiaLimpa.cs). O motor do duplo não guarda o PDF enviado: a "cópia limpa"
 * é um PDF pequeno gerado aqui, que diz com todas as letras que é fictício.
 */
export function baixarCopiaLimpa(ctx: Contexto): RespostaDoDuplo {
  const doc = documentoVisto(ctx, ctx.parametros['documentId'])
  if (!doc || !podeBaixarCopia(ctx)) return naoEncontrado(ctx)
  const pdf = escreverPdf('Cópia limpa fictícia (duplo do Sanduleak)', [
    'Este arquivo foi gerado pelo duplo do back do Sanduleak, só para teste de software.',
    'Não é um laudo e não contém dado de saúde de ninguém.',
    '',
    `Documento: ${doc.id}`,
    `Páginas: ${doc.totalDePaginas ?? 0}`,
  ])
  return arquivo(pdf, 'application/pdf', {
    'cache-control': 'no-store',
    'content-disposition': anexo(`documento-${guidN(doc.id)}.pdf`),
  })
}

/** Quem pede pode baixar a cópia limpa deste documento (com as lacunas, conferido antes do código do dia). */
export function podeBaixarCopia(ctx: Contexto): boolean {
  const doc = documentoVisto(ctx, ctx.parametros['documentId'])
  return doc !== null && COM_COPIA.includes(doc.status) && (ctx.acesso.permissao === 'sim' || doc.enviadoPor === quem(ctx).id)
}

function tipoDoAutor(tipo: string): string {
  if (tipo === 'responsavel') return 'família'
  if (tipo === 'escola' || tipo === 'instrutor') return 'escola'
  if (tipo === 'visitante') return 'visitante'
  return 'profissional'
}

/**
 * GET /children/{id}/downloads/timeline.pdf (BaixarLinhaDoTempo.cs): datas, tipos, autores e situação, sem valor de
 * exame e sem nome da criança. "Só os próprios" recebe só as próprias entradas.
 */
export function baixarLinhaDoTempo(ctx: Contexto): RespostaDoDuplo {
  const linhas: string[] = []
  for (const l of linhasVisiveis(ctx).slice(0, 2000)) {
    const usuario = usuarioPorId(ctx.estado, l.autor)
    if (!usuario) continue
    const autor = usuario.nome === null ? tipoDoAutor(usuario.tipo) : `${usuario.nome} (${tipoDoAutor(usuario.tipo)})`
    const selo = temSelo(ctx.estado, l.autor, ctx.agora) ? ', verificado' : ''
    const informado = l.dataInformada === null ? '' : ` (${l.tipoInformado ?? ''}, de ${diaBrasileiro(l.dataInformada)})`
    linhas.push(`${dataHoraDeBrasilia(l.ms)}  ${l.tipo}${informado}  ${l.status}  por ${autor}${selo}`)
  }
  linhas.unshift(`Gerado em ${dataHoraDeBrasilia(ctx.agora)} (horário de Brasília).`, '')
  return arquivo(escreverPdf('Linha do tempo do histórico no Sanduleak', linhas), 'application/pdf', {
    'cache-control': 'no-store',
    'content-disposition': anexo('linha-do-tempo.pdf'),
  })
}
