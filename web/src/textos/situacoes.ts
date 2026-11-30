// Situação do documento, do registro e de cada página, nas palavras de web/maquetes/10-enviar.html
// ("Texto de cada situação"). O código vem de contrato/codigos.ts; a tela nunca mostra o código cru.
import type { EstadoDaPagina, StatusDoDocumento } from '../../contrato/codigos.ts'
import type { SituacaoDoRegistro } from '../api/modelos.ts'

// O estado "descartado" (back d4f1cdb) já está no contrato, mas em STATUS_QUE_NAO_CHEGA (contrato/codigos.ts), fora de
// STATUS_DO_DOCUMENTO de propósito: o documento descartado deixa de existir para quem olha (404), e nenhuma resposta
// o traz. As linhas de "descartado" abaixo nunca chegam à tela. Escrita como constante solta, a lista deixa o tipo
// cobrar os estados que chegam sem quebrar com o que sobra.
const SITUACOES = {
  recebido: 'Recebido',
  limpando: 'Preparando para a leitura',
  aguardando_leitura: 'Aguardando leitura',
  lendo: 'Lendo',
  aguardando_conferencia: 'Aguardando confirmação',
  sem_leitura_automatica: 'Sem leitura automática',
  conferido: 'Conferido',
  nao_confirmado: 'Não confirmado',
  recusado: 'Não foi lido',
  indisponivel_no_motor: 'Documento indisponível',
  descartado: 'Descartado',
}
export const SITUACAO_DO_DOCUMENTO: Record<StatusDoDocumento, string> = SITUACOES

const DETALHES = {
  limpando: 'Ao terminar, o documento vai para a leitura.',
  nao_confirmado: 'Quem enviou perdeu o acesso antes de conferir. Nenhum valor entra em Exames.',
  indisponivel_no_motor: 'O leitor não tem mais este documento. Envie de novo.',
  descartado: 'Quem enviou descartou este laudo antes de confirmar. Nenhum valor entra em Exames.',
}
/** Mais uma frase, quando a situação pede explicação. */
export const DETALHE_DO_DOCUMENTO: Partial<Record<StatusDoDocumento, string>> = DETALHES

export const SITUACAO_DO_REGISTRO: Record<SituacaoDoRegistro, string> = {
  lendo: 'Lendo',
  aguardando: 'Aguardando confirmação',
  conferido: 'Conferido',
  sem_leitura: 'Sem leitura automática',
  manual: 'Registro à mão',
  nao_confirmado: 'Não confirmado',
  recusado: 'Não foi lido',
}

export const SITUACAO_DA_PAGINA: Record<EstadoDaPagina, string> = {
  aguardando: 'Esperando',
  lendo: 'Lendo',
  pronta: 'Lida',
  falhou: 'Não foi lida',
}

/** "Lendo a página 2 de 3"; depois de uns 30 s, "Ainda lendo a página 2 de 3". */
export function lendoAPagina(numero: number, total: number, demorando = false): string {
  return `${demorando ? 'Ainda lendo' : 'Lendo'} a página ${numero} de ${total}`
}

/** Página que o leitor não leu: fica guardada, e nenhum valor dela entra. */
export const PAGINA_NAO_LIDA = 'Fica guardada, e nenhum valor dela entra. As outras páginas seguem.'

export const ESPERA_ESGOTADA = {
  titulo: 'A leitura ainda não começou',
  acao: 'Ver se a leitura começou',
} as const
