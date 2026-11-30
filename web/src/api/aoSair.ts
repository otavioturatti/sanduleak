/**
 * O que precisa ser apagado da memória da aba quando a conta sai (por "Sair", por falta de uso ou por um 401).
 *
 * Quem guarda coisa fora do cache das consultas (uma prévia de página, um nome aceito, um rascunho) registra aqui
 * a própria limpeza com `aoSair`. Quem encerra a sessão chama `limparAoSair`. Assim a moldura não precisa conhecer
 * as telas, e nada de uma conta sobra para a próxima no mesmo navegador.
 */
const limpezas = new Set<() => void>()

/** Registra uma limpeza. Devolve a função que desfaz o registro. */
export function aoSair(limpar: () => void): () => void {
  limpezas.add(limpar)
  return () => {
    limpezas.delete(limpar)
  }
}

/** Roda todas as limpezas registradas. Uma que falhe não impede as outras. */
export function limparAoSair(): void {
  for (const limpar of limpezas) {
    try {
      limpar()
    } catch {
      // A limpeza de uma tela não pode impedir a saída nem a limpeza das outras.
    }
  }
}
