// O que as duas telas da escola dividem. O texto de falha da escola é `textoDoErro(erro, 'escola')`, de
// src/textos/erros.ts: nunca fala de laudo, exame, valor nem do leitor.

/** O que a tela da observação deixa no histórico ao voltar para a casa: a observação guardada e a hora. */
export interface ObservacaoGuardada {
  observacaoGuardada: { id: string; em: string }
}

export function lerGuardada(estado: unknown): ObservacaoGuardada['observacaoGuardada'] | null {
  if (typeof estado !== 'object' || estado === null || !('observacaoGuardada' in estado)) return null
  const guardada = (estado as Partial<ObservacaoGuardada>).observacaoGuardada
  return guardada && typeof guardada.id === 'string' && typeof guardada.em === 'string' ? guardada : null
}
