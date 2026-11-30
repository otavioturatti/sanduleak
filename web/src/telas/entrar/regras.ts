// Regras da entrada, sem tela: o que vai para o back e o que a tela diz quando o pedido não está bom.
// O back confere tudo de novo (PedirLink.cs, ConfirmarLink.cs, ConfirmarAparelho.cs); a tela confere antes para
// dizer o problema perto do campo, sem gastar um dos 5 pedidos por minuto da rede.
import { FORMATO, type TipoDeConta } from '../../../contrato/codigos.ts'
import type { ErroDaApi } from '../../api/erros.ts'
import type { Grupo } from '../../api/modelos.ts'
import { textoDoErro, type TextoDoErro } from '../../textos/erros.ts'

/** O mesmo formato que o back aceita: algo@algo.algo, sem espaço, até 254 letras. */
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

/**
 * O celular como o back aceita: só algarismos, com o "+" na frente se a pessoa escreveu.
 * "(00) 90000-0001" vira "00900000001"; "+55 00 90000-0001" vira "+5500900000001".
 */
export function celularParaEnviar(digitado: string): string {
  const texto = digitado.trim()
  const digitos = texto.replace(/\D/g, '')
  return texto.startsWith('+') ? `+${digitos}` : digitos
}

export interface ErrosDoPedido {
  email?: string
  celular?: string
}

/** O que impede de pedir o link. Vazio: pode pedir. */
export function errosDoPedido(email: string, celular: string): ErrosDoPedido {
  const erros: ErrosDoPedido = {}
  const limpo = email.trim()
  if (limpo === '') erros.email = 'Escreva o seu e-mail.'
  else if (limpo.length > 254 || !EMAIL.test(limpo)) erros.email = 'Confira o e-mail. Ele precisa do @ e do domínio, como nome@exemplo.com.'

  const enviado = celularParaEnviar(celular)
  const digitos = enviado.replace('+', '')
  if (digitos === '') erros.celular = 'Escreva o seu celular, com DDD.'
  else if (digitos.length < 10) erros.celular = 'Falta número. Escreva o DDD e o celular, como (00) 90000-0000.'
  else if (!FORMATO.celular.test(enviado)) erros.celular = 'O celular passou de 15 números. Confira.'
  return erros
}

export function temErro(erros: ErrosDoPedido): boolean {
  return erros.email !== undefined || erros.celular !== undefined
}

/**
 * O token do link de entrada. O back escreve o link com o token no fragmento ("#t=..."), que não vai para nenhum
 * servidor: só o clique em Entrar manda. Nulo: o link chegou incompleto.
 */
export function tokenDoEndereco(fragmento: string): string | null {
  const parametros = new URLSearchParams(fragmento.replace(/^#/, ''))
  const token = parametros.get('t')
  return token && /^[A-Za-z0-9_-]{8,}$/.test(token) ? token : null
}

export function codigoCompleto(codigo: string): boolean {
  return FORMATO.codigoDeSeisDigitos.test(codigo)
}

/**
 * O que a tela de entrada diz de uma falha. O 429 não traz código nem prazo: a tela só sabe que a janela é de
 * 1 minuto e que ela soma os pedidos da rede inteira (Api/Program.cs:80-87).
 */
export function textoDaFalhaNaEntrada(erro: ErroDaApi, onde: 'pedido' | 'codigo'): TextoDoErro {
  if (erro.tipo === 'limite') {
    return onde === 'pedido'
      ? {
          titulo: 'Muitos pedidos desta rede em pouco tempo',
          oQueFazer:
            'Espere 1 minuto e peça de novo. O limite é de 5 pedidos por minuto e soma os pedidos de link e as tentativas de código feitos da mesma rede, como a de uma escola ou de uma clínica.',
        }
      : {
          titulo: 'Muitos pedidos desta rede em pouco tempo',
          oQueFazer: 'Espere 1 minuto e digite de novo. As tentativas de código contam no limite de 5 pedidos por minuto da rede.',
        }
  }
  return textoDoErro(erro)
}

/** O back aceita 5 tentativas por código (ConfirmarAparelho.cs:17); depois, só outro link. */
export const TENTATIVAS_DO_CODIGO = 5

/** O texto colado ao campo do código: faltam números, código errado, as 5 tentativas gastas, muitos pedidos ou outra falha. */
export function erroDoCodigo(erro: ErroDaApi | null, tentativasErradas: number, faltaNumero: boolean): TextoDoErro | null {
  if (faltaNumero) return { titulo: 'Faltam números.', oQueFazer: 'O código do SMS tem 6 números.' }
  if (erro === null) return null
  if (erro.codigo === 'codigo_invalido' && tentativasErradas >= TENTATIVAS_DO_CODIGO) {
    return { titulo: 'Este código deixou de valer.', oQueFazer: 'Foram 5 tentativas. Peça outro link: recomeça pelo e-mail.' }
  }
  const texto = textoDaFalhaNaEntrada(erro, 'codigo')
  return { titulo: `${texto.titulo}.`, oQueFazer: texto.oQueFazer }
}

/** A estrela de quem usa, pelo tipo da conta. Nula no back de hoje, que não diz o tipo. */
export function grupoDaConta(tipo: TipoDeConta | null): Grupo | null {
  if (tipo === 'responsavel') return 'familia'
  if (tipo === 'profissional') return 'saude'
  if (tipo === 'escola' || tipo === 'instrutor') return 'escola'
  return null
}
