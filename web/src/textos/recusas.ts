// Recusas do leitor, nas palavras de web/maquetes/10-enviar.html. Em toda recusa a cópia que chegou ao leitor foi
// apagada; o arquivo no aparelho continua com a pessoa. O texto diz o problema e o que fazer; não inventa a causa.
import type { Recusa } from '../../contrato/codigos.ts'

export interface TextoDaRecusa {
  problema: string
  oQueFazer: string
}

export const RECUSAS: Record<Recusa, TextoDaRecusa> = {
  grande_demais: {
    problema: 'Este arquivo passa de 50 MB.',
    oQueFazer: 'Salve o PDF em tamanho menor, ou só com as páginas do documento, e escolha de novo.',
  },
  tipo_nao_aceito: {
    problema: 'Este arquivo não é PDF.',
    oQueFazer: 'Por enquanto só PDF entra. Salve como PDF e escolha de novo.',
  },
  senha_de_abertura: {
    problema: 'Este PDF pede senha para abrir.',
    oQueFazer: 'Salve uma cópia sem senha e envie de novo.',
  },
  paginas_demais: {
    problema: 'Este PDF tem mais de 100 páginas.',
    oQueFazer: 'Envie só as páginas do documento.',
  },
  pagina_grande_demais: {
    problema: 'Uma página passa do tamanho que o leitor aceita.',
    oQueFazer: 'Gere o PDF de novo e envie.',
  },
  nao_abriu: {
    problema: 'O leitor não conseguiu abrir este PDF.',
    oQueFazer: 'O arquivo pode estar danificado. Baixe o PDF de novo, ou peça outro ao laboratório, e envie.',
  },
  tempo_esgotado: {
    problema: 'O leitor levou tempo demais para abrir este PDF.',
    oQueFazer: 'Tente de novo. Se repetir, envie só as páginas do documento.',
  },
  memoria_esgotada: {
    problema: 'Este PDF é pesado demais para o leitor abrir.',
    oQueFazer: 'Tente de novo. Se repetir, envie só as páginas do documento.',
  },
  limite_diario: {
    problema: 'Você chegou ao limite do dia: 50 envios ou 300 páginas.',
    oQueFazer: 'Envie de novo amanhã. O dia conta no horário de Brasília.',
  },
  fora_da_lista_de_ficticios: {
    problema: 'Este laudo não está na lista de laudos fictícios.',
    oQueFazer: 'Nesta fase de teste, só entram os laudos de exemplo.',
  },
}

const RECUSA_DESCONHECIDA: TextoDaRecusa = {
  problema: 'O leitor não leu este documento.',
  oQueFazer: 'Confira o arquivo e envie de novo.',
}

/** O código vem do back e a lista pode crescer: código novo cai no texto geral, sem mostrar o código. */
export function textoDaRecusa(codigo: string | null | undefined): TextoDaRecusa {
  if (codigo && Object.hasOwn(RECUSAS, codigo)) return RECUSAS[codigo as Recusa]
  return RECUSA_DESCONHECIDA
}
