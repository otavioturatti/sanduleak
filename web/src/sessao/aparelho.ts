// Identificador do aparelho (deviceId). O back usa para saber se este navegador já entrou antes: aparelho
// conhecido entra só com o link; aparelho novo recebe um código por SMS.
// Não é segredo e não identifica a pessoa sozinho. Com o instante do último uso (sessao/entreAbas.ts) e as posições
// de rolagem que o roteador guarda no armazenamento da aba (`react-router-scroll-positions`), é tudo o que o front
// guarda no navegador. Nada de dado de saúde, token ou código vai para o armazenamento do navegador.
import { FORMATO } from '../../contrato/codigos.ts'

const CHAVE = 'sdlk_aparelho'
const ALFABETO = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'

/** Guarda só na memória quando o navegador não deixa gravar (janela anônima, armazenamento bloqueado). */
let naMemoria: string | null = null

function novo(): string {
  // 32 caracteres de um alfabeto de 64: cada byte aleatório vira um caractere sem viés (256 é múltiplo de 64).
  const bytes = crypto.getRandomValues(new Uint8Array(32))
  return Array.from(bytes, (b) => ALFABETO[b % 64]).join('')
}

export interface Armazenamento {
  getItem(chave: string): string | null
  setItem(chave: string, valor: string): void
}

/**
 * Devolve o identificador deste navegador, criando um na primeira vez.
 * Valor guardado fora do formato que o back aceita (alguém mexeu) é trocado por um novo.
 */
export function idDoAparelho(armazenamento?: Armazenamento): string {
  const onde = armazenamento ?? (typeof localStorage === 'undefined' ? undefined : localStorage)
  try {
    const guardado = onde?.getItem(CHAVE)
    if (guardado && FORMATO.deviceId.test(guardado)) return guardado
  } catch {
    // Sem acesso ao armazenamento: segue com o da memória.
  }
  if (naMemoria === null) naMemoria = novo()
  try {
    onde?.setItem(CHAVE, naMemoria)
  } catch {
    // Não gravou: o identificador vale até a aba fechar, e o próximo acesso pede o código de novo.
  }
  return naMemoria
}

/** Só para teste: esquece o identificador da memória. */
export function esquecerAparelhoDaMemoria(): void {
  naMemoria = null
}
