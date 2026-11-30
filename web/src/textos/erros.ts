// O que a tela diz quando uma chamada ao back falha. A tela nunca mostra o código cru: mostra o problema e o que
// fazer. Cada tela pode dizer mais perto do contexto (o texto do envio, do código do SMS); estes são os comuns.
// 404 diz "não encontramos" sem dizer se o recurso existe: vale para "não existe" e para "sem permissão".
import type { CodigoDeErro } from '../../contrato/codigos.ts'
import { ehErroDaApi, type TipoDeErro } from '../api/erros.ts'

export interface TextoDoErro {
  titulo: string
  oQueFazer: string
}

export const ERROS_POR_CODIGO: Record<CodigoDeErro, TextoDoErro> = {
  dados_invalidos: { titulo: 'Confira o que foi preenchido', oQueFazer: 'Algum campo está fora do formato. Corrija e tente de novo.' },
  link_invalido: { titulo: 'Este link de entrada não vale mais', oQueFazer: 'Peça outro link: ele chega no seu e-mail.' },
  codigo_invalido: { titulo: 'Este código não confere ou já venceu', oQueFazer: 'Confira os 6 números no SMS e digite de novo.' },
  codigo_desconhecido: { titulo: 'Este código não confere ou já venceu', oQueFazer: 'Confira os 6 números no SMS e digite de novo.' },
  convite_invalido: { titulo: 'Este convite não vale mais', oQueFazer: 'Peça um convite novo a quem convidou você.' },
  cursor_invalido: { titulo: 'Não deu para buscar os registros mais antigos', oQueFazer: 'Abra a linha do tempo de novo.' },
  data_coleta_obrigatoria: { titulo: 'Falta a data da coleta', oQueFazer: 'Escreva a data que está no laudo e confirme de novo.' },
  decisao_invalida: { titulo: 'Esta decisão não vale para este valor', oQueFazer: 'Escolha outra das opções do valor.' },
  origem_invalida: { titulo: 'O pedido não foi aceito', oQueFazer: 'Abra o aplicativo pelo endereço de sempre e tente de novo.' },
  codigo_do_dia: { titulo: 'Para baixar, falta o código do SMS', oQueFazer: 'Peça o código e digite os 6 números.' },
  nao_encontrado: { titulo: 'Não encontramos o que você procurou', oQueFazer: 'Confira o endereço ou volte para a lista de crianças.' },
  conta_de_outro_tipo: { titulo: 'Esta conta é de outro tipo', oQueFazer: 'Entre com a conta que recebeu o convite.' },
  contato_em_uso: { titulo: 'Este contato já está em outra conta', oQueFazer: 'Entre com essa conta ou use outro e-mail e celular.' },
  decisoes_pendentes: { titulo: 'Ainda há valores para decidir', oQueFazer: 'Decida cada valor em dúvida e confirme de novo.' },
  documento_com_leitura: { titulo: 'Este documento já tem tipo e data', oQueFazer: 'O registro à mão vale uma vez só.' },
  documento_de_profissional: { titulo: 'Este laudo foi enviado por um profissional', oQueFazer: 'Só o laudo enviado pela família pede a conferência do médico.' },
  entre_na_conta: { titulo: 'Entre na sua conta para continuar', oQueFazer: 'Peça um link de entrada.' },
  ja_decidido: { titulo: 'Este valor já foi decidido', oQueFazer: 'A tela mostra a decisão que ficou guardada.' },
  ja_e_responsavel: { titulo: 'Você já é responsável por esta criança', oQueFazer: 'Abra a criança pela lista de crianças.' },
  ja_tem_acesso: { titulo: 'Esta pessoa já tem acesso', oQueFazer: 'Não é preciso convidar de novo.' },
  pagina_ja_confirmada: { titulo: 'Esta página já foi confirmada', oQueFazer: 'Os valores dela já estão guardados.' },
  proprio_item: { titulo: 'Isso não vale para o que você mesmo registrou', oQueFazer: 'Outra pessoa da equipe é quem faz.' },
  troca_recente: { titulo: 'Um contato da sua conta foi trocado há pouco', oQueFazer: 'Tente de novo 24 horas depois da troca.' },
  tamanho_ausente: { titulo: 'O envio não deu certo', oQueFazer: 'Tente de novo.' },
  grande_demais: { titulo: 'Este arquivo passa de 50 MB', oQueFazer: 'Salve o PDF em tamanho menor, ou só com as páginas do documento, e escolha de novo.' },
  downloads_travados: {
    titulo: 'Downloads parados por enquanto',
    oQueFazer: 'Um contato da sua conta foi trocado nas últimas 24 horas. Os downloads voltam 24 horas depois da troca. Ver o laudo continua liberado.',
  },
  motor_falhou: { titulo: 'O leitor de laudos não aceitou o envio', oQueFazer: 'Tente de novo. Se repetir, avise o time.' },
  motor_indisponivel: { titulo: 'O leitor de laudos não respondeu', oQueFazer: 'Tente agora. Se falhar de novo, espere uns minutos.' },
  motor_ocupado: { titulo: 'O leitor de laudos está ocupado', oQueFazer: 'Tente de novo em instantes.' },
}

export const ERROS_POR_TIPO: Record<TipoDeErro, TextoDoErro> = {
  sem_sessao: { titulo: 'Sua entrada venceu', oQueFazer: 'Entre de novo com um link no seu e-mail.' },
  nao_encontrado: ERROS_POR_CODIGO.nao_encontrado,
  limite: { titulo: 'Muitos pedidos desta rede em pouco tempo', oQueFazer: 'Espere 1 minuto e tente de novo.' },
  recusado: { titulo: 'O pedido não foi aceito', oQueFazer: 'Confira o que foi preenchido e tente de novo.' },
  leitor: { titulo: 'O leitor de laudos não respondeu', oQueFazer: 'Tente agora. Se falhar de novo, espere uns minutos.' },
  servidor: { titulo: 'O servidor não respondeu', oQueFazer: 'Tente de novo daqui a pouco.' },
  rede: { titulo: 'A conexão caiu', oQueFazer: 'Confira a internet e tente de novo.' },
  cancelado: { titulo: 'O pedido foi interrompido', oQueFazer: 'Tente de novo.' },
  contrato: { titulo: 'A resposta do servidor veio diferente do combinado', oQueFazer: 'Tente de novo. Se repetir, avise o time.' },
}

/** Para quem é o texto: todos, ou a escola, que nunca lê nada que fale de laudo, exame, valor ou do leitor. */
export type LeitorDoErro = 'todos' | 'escola'

/**
 * Os códigos que a escola pode receber de verdade (entrar, a página dela, a observação, o ciente). Os outros são de
 * telas de saúde e falam de laudo e de valor: na escola eles viram "o servidor não respondeu", sem dizer mais.
 */
const CODIGOS_DA_ESCOLA: ReadonlySet<CodigoDeErro> = new Set<CodigoDeErro>([
  'dados_invalidos',
  'link_invalido',
  'codigo_invalido',
  'codigo_desconhecido',
  'convite_invalido',
  'origem_invalida',
  'nao_encontrado',
  'conta_de_outro_tipo',
  'contato_em_uso',
  'entre_na_conta',
  'troca_recente',
])

/** Palavras que nenhum texto da escola pode ter (o teste confere cada código e cada tipo de falha). */
export const PALAVRAS_QUE_A_ESCOLA_NAO_VE = /exame|laudo|valor|curva|gr[aá]fico|leitor/i

/**
 * O texto de qualquer falha: código do back, se veio; senão, o tipo da falha; senão, o texto geral. Para a escola,
 * código de tela de saúde e falha do leitor de laudos viram o texto geral do servidor.
 */
export function textoDoErro(erro: unknown, para: LeitorDoErro = 'todos'): TextoDoErro {
  if (!ehErroDaApi(erro)) return ERROS_POR_TIPO.servidor
  if (para === 'escola') {
    if (erro.codigo) return CODIGOS_DA_ESCOLA.has(erro.codigo) ? ERROS_POR_CODIGO[erro.codigo] : ERROS_POR_TIPO.servidor
    return erro.tipo === 'leitor' ? ERROS_POR_TIPO.servidor : ERROS_POR_TIPO[erro.tipo]
  }
  if (erro.codigo) return ERROS_POR_CODIGO[erro.codigo]
  return ERROS_POR_TIPO[erro.tipo]
}

/** Para a tela de erro geral: algo quebrou dentro do aplicativo, não no pedido. */
export const ERRO_DA_TELA: TextoDoErro = {
  titulo: 'Esta tela não abriu',
  oQueFazer: 'Tente de novo. Se repetir, volte para a lista de crianças e abra a criança outra vez.',
}

export const NAO_ENCONTRADO: TextoDoErro = {
  titulo: 'Não encontramos esta página',
  oQueFazer: 'O endereço pode estar errado, ou a página não é para esta conta.',
}
