// A linha do tempo (GET /children/{id}/timeline) e o documento (GET /documents/{id}).
//
// Três backs vivos (29/11/2026): o da dev (d4f1cdb) manda origem, laboratório, coleta, `podeConferir` e `recusa` no
// registro e as bandeiras pode* no documento; o da demonstração (origin/arthur-correcoes-back) e os mais velhos não
// mandam nada disso; o corrigido (servidor falso com as lacunas) manda tudo. Cada campo tem caminho de reserva, e o
// que o back calcula sem olhar o estado (podeConferir, podeBaixar, podeDescartar) é cruzado aqui com a situação.
import { STATUS_COM_IMAGEM, type StatusDoDocumento } from '../../../contrato/codigos.ts'
import type * as e from '../../../contrato/esquemas.ts'
import { andamentoDaLeitura, emAndamento } from '../../dominio/envio/acompanhar.ts'
import { tituloDoLaudo } from '../../dominio/formatar.ts'
import type { Documento, LinhaDoTempo, Registro, SeloDoRegistro, SituacaoDoRegistro } from '../modelos.ts'
import {
  diaDoInstante,
  enviadoPorQuemOlha,
  ladoDoDocumento,
  laudoDaFamiliaAbreParaONivelTudo,
  paginaServida,
  podeAlgo,
  podeSempre,
  quemConferiu,
  quemEnviou,
  semConferenciaDoMedico,
  type ContextoDoAdaptador,
} from './comum.ts'

/** Estados finais (DocumentStateMachine.cs:12-16): daqui o documento não sai, nem para "descartado". */
const ESTADOS_FINAIS: readonly StatusDoDocumento[] = ['conferido', 'nao_confirmado', 'recusado', 'indisponivel_no_motor']

function temCopia(status: StatusDoDocumento): boolean {
  return (STATUS_COM_IMAGEM as readonly StatusDoDocumento[]).includes(status)
}

function situacaoDoRegistro(bruto: e.Registro): SituacaoDoRegistro {
  if (bruto.status === 'recusado') return 'recusado'
  if (bruto.tipo === 'manual') return 'manual'
  if (bruto.status === 'sem_leitura_automatica') return 'sem_leitura'
  if (bruto.status === 'nao_confirmado') return 'nao_confirmado'
  if (bruto.status === 'conferido') return 'conferido'
  // "aguardando" junta a leitura em andamento e o lido à espera de conferência; só o campo LACUNA separa.
  return bruto.statusDoDocumento !== undefined && emAndamento(bruto.statusDoDocumento) ? 'lendo' : 'aguardando'
}

/** Título do registro: o tipo informado à mão, ou o laudo com o laboratório quando ele é conhecido. */
export function tituloDoRegistro(tipo: e.Registro['tipo'], laboratorio: string | null, tipoInformado: string | null): string {
  if (tipo === 'manual') return tipoInformado ?? 'Documento registrado à mão'
  if (laboratorio !== null) return tituloDoLaudo(laboratorio)
  return tipo === 'exame' ? 'Laudo de exames' : 'Documento enviado'
}

const SELO_DA_SITUACAO: Readonly<Record<SituacaoDoRegistro, SeloDoRegistro | null>> = {
  lendo: null,
  aguardando: 'aguardando_confirmacao',
  conferido: 'conferido',
  sem_leitura: 'sem_leitura',
  manual: 'registrado_a_mao',
  nao_confirmado: 'nao_confirmado',
  recusado: 'recusado',
}

export function adaptarRegistro(bruto: e.Registro, ctx: ContextoDoAdaptador): Registro {
  const situacao = situacaoDoRegistro(bruto)
  const origem = ladoDoDocumento(bruto.origem)
  const laboratorio = bruto.laboratorio ?? null
  const deQuemOlha = enviadoPorQuemOlha(ctx, bruto.documentId, bruto.autor, bruto.enviadoPorVoce)
  const enviadoPor = quemEnviou(ctx, bruto.autor, bruto.origem, deQuemOlha ?? undefined, bruto.verificado)
  // Sem `dataDoDocumento` (LACUNA), a coleta do registro é a do cabeçalho, que o back manda mesmo quando ela ainda
  // está "para confirmar", e que não muda quando a pessoa informa outra ao confirmar: não vale como data do documento.
  const dataDoDocumento =
    bruto.dataDoDocumento !== undefined ? bruto.dataDoDocumento : bruto.tipo === 'manual' ? bruto.dataInformada : null
  const ordenadaPeloDocumento = bruto.dataDoDocumento !== undefined
  const semMedico =
    bruto.tipo !== 'manual' &&
    (situacao === 'lendo' || situacao === 'aguardando' || situacao === 'conferido') &&
    semConferenciaDoMedico(origem, bruto.conferencias)

  const selos: SeloDoRegistro[] = []
  const daSituacao = SELO_DA_SITUACAO[situacao]
  if (daSituacao !== null) selos.push(daSituacao)
  if (origem === 'familia') selos.push('enviado_pela_familia')
  if (semMedico) selos.push('sem_conferencia_do_medico')
  if (enviadoPor.verificado) selos.push('verificado')

  // O `podeConferir` do back (desde d4f1cdb) diz que o documento é de quem olha, em qualquer situação: só vale com o
  // laudo aguardando. Sem ele (back da demonstração), "conferir" vale por tentativa para quem tem a ação.
  const podeConferir = situacao === 'aguardando' && (bruto.podeConferir ?? podeAlgo(ctx.perfil, 'ConfirmarLeitura'))
  const podeConferirTambem = bruto.podeConferirTambem ?? false
  // "Espera por você" só com o laudo já lido: "aguardando" também cobre a leitura em andamento, e só o
  // `statusDoDocumento` (LACUNA) separa. Sem ele, a tela não diz que falta você confirmar.
  const esperaPorVoce =
    podeConferirTambem ||
    (bruto.podeConferir === true && situacao === 'aguardando' && bruto.statusDoDocumento === 'aguardando_conferencia')
  // O laudo aguardando que quem olha pode conferir, sem se saber se a leitura terminou (nenhum back vivo manda
  // `statusDoDocumento`): a tela diz isso com honestidade ("1 laudo seu ainda não foi confirmado").
  const podeEsperarPorVoce =
    situacao === 'aguardando' &&
    bruto.statusDoDocumento === undefined &&
    (bruto.podeConferir ?? (deQuemOlha === true && podeAlgo(ctx.perfil, 'ConfirmarLeitura')))
  const comCopia = situacao !== 'recusado' && (bruto.statusDoDocumento === undefined || temCopia(bruto.statusDoDocumento))

  return {
    documentId: bruto.documentId,
    tipo: bruto.tipo === 'manual' ? 'manual' : bruto.tipo === 'exame' ? 'laudo' : 'documento',
    titulo: tituloDoRegistro(bruto.tipo, laboratorio, bruto.tipoInformado),
    situacao,
    dataDoDocumento,
    enviadoEm: bruto.data,
    dataNoFio: ordenadaPeloDocumento && dataDoDocumento !== null ? dataDoDocumento : diaDoInstante(bruto.data),
    laboratorio,
    enviadoPor,
    origem,
    selos,
    valoresAConferir: bruto.itensAConferir ?? null,
    podeConferir,
    podeConferirTambem,
    esperaPorVoce,
    podeEsperarPorVoce,
    // Sem a resposta do back (LACUNA nos dois backs vivos), "não" só quando se sabe; senão a tela tenta a página.
    podeAbrir: comCopia && (bruto.podeAbrir ?? paginaServida(ctx.perfil, deQuemOlha, bruto.podeConferir === true)),
    podeBaixar:
      comCopia &&
      (bruto.podeBaixar ?? (podeSempre(ctx.perfil, 'Baixar') || (enviadoPor.ehVoce && podeAlgo(ctx.perfil, 'Baixar')))),
    miniatura: bruto.miniatura ?? null,
    recusa: bruto.recusa ?? null,
    conferidoPor: quemConferiu(ctx, bruto.conferencias),
    semConferenciaDoMedico: semMedico,
  }
}

/** As páginas já pedidas da linha do tempo, juntas. */
export function adaptarLinhaDoTempo(paginas: readonly e.LinhaDoTempo[], ctx: ContextoDoAdaptador): LinhaDoTempo {
  const brutos = paginas.flatMap((p) => p.items)
  const registros = brutos.map((r) => adaptarRegistro(r, ctx))
  return {
    registros,
    esperamPorVoce: registros.filter((r) => r.esperaPorVoce),
    temMais: (paginas[paginas.length - 1]?.nextCursor ?? null) !== null,
    ordenadaPeloDocumento: brutos.length === 0 || brutos.some((r) => r.dataDoDocumento !== undefined),
  }
}

export function adaptarDocumento(bruto: e.Documento, ctx: ContextoDoAdaptador): Documento {
  const origem = ladoDoDocumento(bruto.origem)
  // Sem a resposta do back (o da demonstração), o documento enviado por esta aba é de quem olha; o resto, não se sabe.
  const deQuemOlha = enviadoPorQuemOlha(ctx, bruto.documentId, undefined, bruto.enviadoPorVoce)
  const enviadoPorVoce = deQuemOlha === true
  const cabecalho = bruto.cabecalho
  // Data em dúvida não é "coleta em": só vale a aceita pelo leitor ou a do laudo já conferido.
  const coletaValida = cabecalho !== null && (cabecalho.situacaoDataColeta === 'aceitar' || bruto.status === 'conferido')
  // As bandeiras do back (desde d4f1cdb) não olham o estado: cada uma é cruzada com o que a rota dela aceita.
  const conferindo = bruto.status === 'aguardando_conferencia'
  const descartavel = !ESTADOS_FINAIS.includes(bruto.status) && !bruto.paginas.some((p) => p.confirmada)
  return {
    id: bruto.documentId,
    status: bruto.status,
    emAndamento: emAndamento(bruto.status),
    recusa: bruto.recusa,
    totalDePaginas: bruto.totalDePaginas,
    paginas: bruto.paginas.map((p) => ({ numero: p.numero, estado: p.estado, confirmada: p.confirmada })),
    paginasLidas: andamentoDaLeitura(bruto).lidas,
    laboratorio: cabecalho?.laboratorio ?? null,
    dataColeta: coletaValida ? cabecalho.dataColeta : null,
    dataLiberacao: cabecalho?.dataLiberacao ?? null,
    enviadoEm: bruto.enviadoEm,
    origem,
    enviadoPorVoce,
    // O "não" do back da dev ao nível tudo no laudo da família é corrigido (a rota serve a página); sem resposta do
    // back (o da demonstração), "não" só quando se sabe, e a tela tenta a página.
    podeAbrir:
      bruto.podeAbrir !== undefined
        ? bruto.podeAbrir || laudoDaFamiliaAbreParaONivelTudo(ctx.perfil, origem)
        : paginaServida(ctx.perfil, deQuemOlha, bruto.podeConferir === true),
    podeBaixar:
      temCopia(bruto.status) &&
      (bruto.podeBaixar ?? (podeSempre(ctx.perfil, 'Baixar') || (enviadoPorVoce && podeAlgo(ctx.perfil, 'Baixar')))),
    // Sem a bandeira (back da demonstração), por tentativa: o back recusa com 404 se não for de quem olha.
    podeConferir: conferindo && (bruto.podeConferir ?? podeAlgo(ctx.perfil, 'ConfirmarLeitura')),
    podeConferirTambem: bruto.podeConferirTambem ?? false,
    // Sem a bandeira, a rota de descartar pode nem existir (back da demonstração): a ação não é oferecida.
    podeDescartar: descartavel && (bruto.podeDescartar ?? false),
    conferidoPor: quemConferiu(ctx, bruto.conferencias),
    semConferenciaDoMedico: semConferenciaDoMedico(origem, bruto.conferencias),
    childId: bruto.childId ?? null,
    // Sem o campo, o que os backs vivos fazem: recusam a mudança da médica depois da família.
    podeMudarDepoisDaFamilia: bruto.podeMudarDepoisDaFamilia ?? false,
    doContrato: bruto,
  }
}
