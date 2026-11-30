// Monta um laudo já adiantado, sem passar pelo relógio: lido, conferido por quem enviou, registrado à mão ou conferido
// também pelo médico. Serve ao estado inicial (laudos do passado) e à rota de controle POST /__duplo/laudo, para a
// tela abrir direto num laudo esperando conferência. Usa os mesmos caminhos das rotas (aplicar, gravar a confirmação).
import { exameDoCatalogo } from './catalogo.ts'
import { gravarConfirmacao } from './conferencia.ts'
import {
  DOCUMENTO_DO_LAUDO_01,
  DOCUMENTO_DO_LAUDO_02,
  ITENS_DO_LAUDO_01,
  ITENS_DO_LAUDO_01_PAGINA_2,
  ITENS_DO_LAUDO_02,
} from './laudos.ts'
import { aplicar, consultar, imagemDaPagina, roteiroDo } from './motor.ts'
import { novoDocumento } from './rotas/documentos.ts'
import type { Documento, Estado } from './tipos.ts'

/** O que está no papel de cada página do acervo, por exame: o valor certo para decidir um item lido em dúvida. */
const VALOR_DO_PAPEL = new Map<string, number>()
for (const [imagem, itens] of [
  ['laudo01-p1.png', ITENS_DO_LAUDO_01],
  ['laudo01-p2.png', ITENS_DO_LAUDO_01_PAGINA_2],
  ['laudo02-p1.png', ITENS_DO_LAUDO_02],
] as const) {
  for (const item of itens) if (item.exameId !== null && item.valorPadrao !== null) VALOR_DO_PAPEL.set(`${imagem}:${item.exameId}`, item.valorPadrao)
}

export interface PedidoDeLaudo {
  id: string
  criancaId: string
  enviadoPor: string
  origem: 'familia' | 'profissional'
  /** Nome do cenário de envio, ou de um laudo antigo do acervo (antigo-2023-04, antigo-2023-10). */
  cenario: string
  enviadoEm: number
  /** Nome impresso, quando a criança não é o Benício (o acervo é todo dele). */
  pacienteImpresso: string | null
  protocolo: string
  /** `lido`: para em "aguardando conferência" (ou onde o cenário parar); `conferido`: quem enviou decide e confirma. */
  ate: 'lido' | 'conferido'
  /** Para o cenário sem leitura: o registro à mão de quem enviou. */
  manual?: { tipo: string; data: string }
  /** O médico nível tudo que conferiu também o laudo da família. */
  validadoPor?: { usuarioId: string; em: number }
}

/** A data da coleta que está no papel, para o cenário em que o leitor não a achou. */
function coletaDoPapel(documento: Documento): string {
  const c = documento.cabecalho
  if (c?.situacao === 'aceitar' && c.dataColeta !== null) return c.dataColeta
  const daLumeral = imagemDaPagina(documento, 1)?.startsWith('laudo02') ?? false
  return (daLumeral ? DOCUMENTO_DO_LAUDO_02 : DOCUMENTO_DO_LAUDO_01).dataColeta?.valor ?? '2024-03-19'
}

/** Decide cada item em dúvida como está no papel: o valor certo quando o exame é conhecido; senão, "não é exame". */
function decidirComoNoPapel(estado: Estado, documento: Documento, usuarioId: string, em: number): void {
  for (const leitura of estado.leituras) {
    if (leitura.documentoId !== documento.id || leitura.situacao !== 'confirmar') continue
    const imagem = imagemDaPagina(documento, leitura.pagina)
    const certo = leitura.exameId === null ? undefined : VALOR_DO_PAPEL.get(`${imagem}:${leitura.exameId}`)
    estado.decisoes.set(leitura.id, {
      leituraId: leitura.id,
      decisao: certo === undefined ? 'nao_e_exame' : 'corrigido',
      valorCorrigido: certo ?? null,
      unidadeCorrigida: certo === undefined ? null : (exameDoCatalogo(leitura.exameId)?.unidadePadrao ?? leitura.unidadePadrao),
      decididaPor: usuarioId,
      decididaEm: em,
    })
  }
}

export function montarLaudo(estado: Estado, pedido: PedidoDeLaudo, novoId: () => string): Documento {
  const documento = novoDocumento({
    id: pedido.id,
    criancaId: pedido.criancaId,
    enviadoPor: pedido.enviadoPor,
    origem: pedido.origem,
    cenario: pedido.cenario,
    recusaPedida: null,
    enviadoEm: pedido.enviadoEm,
    protocolo: pedido.protocolo,
    pacienteImpresso: pedido.pacienteImpresso,
  })
  estado.documentos.push(documento)
  const roteiro = roteiroDo(documento)
  if (!roteiro) throw new Error(`roteiro ausente: ${pedido.cenario}`)
  const lidoEm = pedido.enviadoEm + 60_000
  aplicar(estado, documento, consultar(roteiro, Number.POSITIVE_INFINITY), lidoEm, novoId)

  const conferidoEm = pedido.enviadoEm + 600_000
  if (pedido.ate === 'conferido' && documento.status === 'aguardando_conferencia') {
    decidirComoNoPapel(estado, documento, pedido.enviadoPor, conferidoEm)
    const coleta = coletaDoPapel(documento)
    for (const pagina of roteiro.paginas.keys()) {
      const gravada = estado.paginas.find((p) => p.documentoId === documento.id && p.numero === pagina + 1)
      if (gravada?.estado === 'pronta' && gravada.confirmadaEm === null) {
        gravarConfirmacao(estado, documento, pagina + 1, pedido.enviadoPor, coleta, conferidoEm, novoId)
      }
    }
  }
  if (pedido.manual && documento.status === 'sem_leitura_automatica') {
    estado.entradas.push({
      id: novoId(),
      criancaId: pedido.criancaId,
      tipo: 'manual',
      documentoId: documento.id,
      autor: pedido.enviadoPor,
      criadaEm: conferidoEm,
      dataInformada: pedido.manual.data,
      tipoInformado: pedido.manual.tipo,
    })
  }
  if (pedido.validadoPor) {
    estado.validacoes.push({ documentoId: documento.id, usuarioId: pedido.validadoPor.usuarioId, em: pedido.validadoPor.em })
  }
  return documento
}
