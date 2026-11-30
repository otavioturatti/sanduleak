// A máquina do envio: em que fase está a tela de enviar e conferir, e o que cada acontecimento muda.
// Sem tela e sem rede: recebe a fase atual e um acontecimento, devolve a fase nova. Quem chama o back e
// conta o tempo é a tela; a máquina só decide.
//
// Enviar e conferir são a mesma tela: depois do envio ela segue o mesmo documento até o fim, e dá para sair
// e voltar (acontecimento `retomar`).
//
// As decisões de cada item e a confirmação de cada página não moram aqui: saem das leituras que o back
// devolve (ver conferencia.ts). A máquina guarda só a fase.
import { LIMITES, type StatusDoDocumento } from '../../../contrato/codigos.ts'
import type { Documento } from '../../../contrato/esquemas.ts'
import { ESPERA, emAndamento, marcaDoAndamento } from './acompanhar.ts'

/** O que a tela sabe do arquivo escolhido. O conteúdo fica com a tela. */
export interface ArquivoEscolhido {
  nome: string
  tamanho: number
  /** Tipo declarado pelo navegador (pode vir vazio). */
  tipo: string
}

export type ProblemaDoArquivo = 'vazio' | 'grande_demais' | 'tipo_nao_aceito'

/**
 * Por que o envio não foi aceito. Fala do envio, não do laudo:
 * - `grande_demais`: passa de 50 MB;
 * - `leitor_ocupado`, `leitor_fora`, `leitor_falhou`: o leitor de laudos não recebeu (dá para tentar de novo);
 * - `rede`: o pedido não chegou;
 * - `sem_sessao`: a pessoa precisa entrar de novo;
 * - `nao_encontrado`: a criança não existe para esta pessoa, ou ela não pode enviar;
 * - `outro`: qualquer outra falha.
 */
export type FalhaDoEnvio =
  | 'grande_demais'
  | 'leitor_ocupado'
  | 'leitor_fora'
  | 'leitor_falhou'
  | 'rede'
  | 'sem_sessao'
  | 'nao_encontrado'
  | 'outro'

export type Fase =
  /** Nenhum arquivo. `problema` diz por que o último escolhido não serviu. */
  | { fase: 'escolher'; problema: ProblemaDoArquivo | null }
  /** Arquivo escolhido e aceito pelas conferências locais, esperando a pessoa mandar. */
  | { fase: 'pronto'; arquivo: ArquivoEscolhido }
  | { fase: 'enviando'; arquivo: ArquivoEscolhido }
  | { fase: 'envio_falhou'; arquivo: ArquivoEscolhido; falha: FalhaDoEnvio }
  /** O back recebeu e a leitura anda. `documento` é nulo até a primeira consulta voltar. */
  | {
      fase: 'acompanhando'
      documentId: string
      documento: Documento | null
      desde: number
      ultimaNovidade: number
      marca: string
    }
  /** Nada mudou por tempo demais. O documento continua no back; a tela para de consultar e explica. */
  | { fase: 'espera_esgotada'; documentId: string; documento: Documento | null }
  /** A leitura terminou e espera a conferência de quem enviou. */
  | { fase: 'conferir'; documentId: string; documento: Documento }
  /** O leitor não conseguiu ler: a pessoa registra data e tipo à mão. */
  | { fase: 'sem_leitura'; documentId: string; documento: Documento }
  /** Recusado. O arquivo foi apagado: a pessoa envia de novo. */
  | { fase: 'recusado'; documentId: string; recusa: string | null }
  | { fase: 'conferido'; documentId: string; documento: Documento }
  /** Saiu da conferência sem confirmação, ou o leitor perdeu o documento. Não há mais o que fazer nele. */
  | { fase: 'encerrado'; documentId: string; status: 'nao_confirmado' | 'indisponivel_no_motor' }

export type Acontecimento =
  | { tipo: 'arquivo_escolhido'; arquivo: ArquivoEscolhido }
  | { tipo: 'arquivo_removido' }
  | { tipo: 'enviar' }
  | { tipo: 'envio_aceito'; documentId: string; agora: number }
  | { tipo: 'envio_falhou'; falha: FalhaDoEnvio }
  /** Chegou uma consulta do documento (ou a resposta de confirmar uma página levou a consultar de novo). */
  | { tipo: 'documento_chegou'; documento: Documento; agora: number }
  /** O relógio andou. Serve para a máquina notar a espera esgotada. */
  | { tipo: 'tempo'; agora: number }
  /** A pessoa pediu para continuar esperando depois da espera esgotada. */
  | { tipo: 'esperar_mais'; agora: number }
  /** A tela abriu num documento que já existe (a pessoa saiu e voltou). */
  | { tipo: 'retomar'; documentId: string; agora: number }
  /** Recomeçar com outro arquivo. */
  | { tipo: 'novo_envio' }

export const INICIO: Fase = { fase: 'escolher', problema: null }

/**
 * Conferências que dá para fazer antes de enviar, para não gastar um envio que o back ou o leitor recusaria.
 * Hoje só PDF: foto vira PDF no aparelho numa etapa futura.
 */
export function problemaDoArquivo(arquivo: ArquivoEscolhido): ProblemaDoArquivo | null {
  if (arquivo.tamanho <= 0) return 'vazio'
  if (arquivo.tamanho > LIMITES.laudoBytes) return 'grande_demais'
  const pareceTerExtensao = /\.pdf$/i.test(arquivo.nome)
  if (arquivo.tipo !== 'application/pdf' && !(arquivo.tipo === '' && pareceTerExtensao)) return 'tipo_nao_aceito'
  return null
}

/** Traduz o erro da porta HTTP (tipo e código) para o motivo que a tela mostra. */
export function falhaDoEnvio(tipo: string, codigo: string | null): FalhaDoEnvio {
  if (codigo === 'grande_demais') return 'grande_demais'
  if (codigo === 'motor_ocupado') return 'leitor_ocupado'
  if (codigo === 'motor_indisponivel') return 'leitor_fora'
  if (codigo === 'motor_falhou') return 'leitor_falhou'
  if (tipo === 'leitor') return 'leitor_fora'
  if (tipo === 'rede') return 'rede'
  if (tipo === 'sem_sessao') return 'sem_sessao'
  if (tipo === 'nao_encontrado') return 'nao_encontrado'
  return 'outro'
}

/** Falhas em que tentar de novo com o mesmo arquivo faz sentido. */
export function podeTentarDeNovo(falha: FalhaDoEnvio): boolean {
  return falha === 'leitor_ocupado' || falha === 'leitor_fora' || falha === 'leitor_falhou' || falha === 'rede'
}

/** A fase que corresponde a um documento, quando a leitura já saiu do andamento. */
function faseDoDocumento(documento: Documento): Fase | null {
  const { documentId } = documento
  const status: StatusDoDocumento = documento.status
  switch (status) {
    case 'aguardando_conferencia':
      return { fase: 'conferir', documentId, documento }
    case 'sem_leitura_automatica':
      return { fase: 'sem_leitura', documentId, documento }
    case 'recusado':
      return { fase: 'recusado', documentId, recusa: documento.recusa }
    case 'conferido':
      return { fase: 'conferido', documentId, documento }
    case 'nao_confirmado':
    case 'indisponivel_no_motor':
      return { fase: 'encerrado', documentId, status }
    default:
      return null
  }
}

function idDoDocumento(fase: Fase): string | null {
  return 'documentId' in fase ? fase.documentId : null
}

export function avancar(fase: Fase, acontecimento: Acontecimento): Fase {
  switch (acontecimento.tipo) {
    case 'arquivo_escolhido': {
      if (fase.fase !== 'escolher' && fase.fase !== 'pronto' && fase.fase !== 'envio_falhou') return fase
      const problema = problemaDoArquivo(acontecimento.arquivo)
      return problema === null ? { fase: 'pronto', arquivo: acontecimento.arquivo } : { fase: 'escolher', problema }
    }

    case 'arquivo_removido':
      return fase.fase === 'pronto' || fase.fase === 'envio_falhou' ? INICIO : fase

    case 'enviar':
      // De `envio_falhou` é a nova tentativa com o mesmo arquivo.
      if (fase.fase === 'pronto') return { fase: 'enviando', arquivo: fase.arquivo }
      if (fase.fase === 'envio_falhou' && podeTentarDeNovo(fase.falha)) return { fase: 'enviando', arquivo: fase.arquivo }
      return fase

    case 'envio_aceito':
      if (fase.fase !== 'enviando') return fase
      return acompanhar(acontecimento.documentId, acontecimento.agora)

    case 'envio_falhou':
      return fase.fase === 'enviando' ? { fase: 'envio_falhou', arquivo: fase.arquivo, falha: acontecimento.falha } : fase

    case 'retomar':
      return acompanhar(acontecimento.documentId, acontecimento.agora)

    case 'documento_chegou': {
      const { documento, agora } = acontecimento
      // Resposta atrasada de outro documento (a pessoa já recomeçou): ignora.
      if (idDoDocumento(fase) !== documento.documentId) return fase
      const terminada = faseDoDocumento(documento)
      if (terminada !== null) return terminada
      if (!emAndamento(documento.status)) return fase
      const marca = marcaDoAndamento(documento)
      if (fase.fase === 'acompanhando') {
        const houveNovidade = marca !== fase.marca
        return { ...fase, documento, marca, ultimaNovidade: houveNovidade ? agora : fase.ultimaNovidade }
      }
      if (fase.fase === 'espera_esgotada') {
        // Só volta a acompanhar sozinha se algo mudou de fato.
        const antes = fase.documento === null ? '' : marcaDoAndamento(fase.documento)
        if (marca === antes) return { ...fase, documento }
        return { fase: 'acompanhando', documentId: documento.documentId, documento, desde: agora, ultimaNovidade: agora, marca }
      }
      return fase
    }

    case 'tempo':
      if (fase.fase !== 'acompanhando') return fase
      if (acontecimento.agora - fase.ultimaNovidade < ESPERA.semNovidadeMaxima) return fase
      return { fase: 'espera_esgotada', documentId: fase.documentId, documento: fase.documento }

    case 'esperar_mais':
      if (fase.fase !== 'espera_esgotada') return fase
      return {
        fase: 'acompanhando',
        documentId: fase.documentId,
        documento: fase.documento,
        desde: acontecimento.agora,
        ultimaNovidade: acontecimento.agora,
        marca: fase.documento === null ? '' : marcaDoAndamento(fase.documento),
      }

    case 'novo_envio':
      // No meio do envio não dá para recomeçar: o pedido já saiu.
      return fase.fase === 'enviando' ? fase : INICIO
  }
}

function acompanhar(documentId: string, agora: number): Fase {
  return { fase: 'acompanhando', documentId, documento: null, desde: agora, ultimaNovidade: agora, marca: '' }
}

/** A tela deve consultar o documento sozinha nesta fase? (Ainda depende da aba visível e do intervalo.) */
export function consultaSozinha(fase: Fase): boolean {
  return fase.fase === 'acompanhando'
}
