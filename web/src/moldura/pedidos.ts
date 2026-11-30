// Um pedido que escreve e falhou sem resposta clara: a conexão caiu, o servidor caiu no meio, a tela desistiu. O
// back pode ter guardado. Repetir às cegas guardaria duas vezes (a observação, o histórico da criança): a tela confere
// antes de repetir. Recusa com código (400, 409...), 401, 404 e 429 dizem com certeza que nada foi guardado.
import { ehErroDaApi } from '../api/erros.ts'

export function ehFalhaAmbigua(erro: unknown): boolean {
  if (!ehErroDaApi(erro)) return true
  return erro.tipo === 'rede' || erro.tipo === 'servidor' || erro.tipo === 'leitor' || erro.tipo === 'cancelado'
}
