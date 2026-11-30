// Os esquemas aceitam campo a mais sem reclamar (o valibot descarta o que não conhece), para o front não
// quebrar quando o back ganhar um campo. Mas campo a mais é sinal de que o contrato ficou para trás.
// Esta função compara o que chegou com o que passou pelo esquema e devolve o caminho de cada chave descartada.
// Uso: os testes de contrato falham se a lista não vier vazia; o cliente HTTP, em desenvolvimento, avisa no console.

/** Caminhos das chaves que estão em `bruto` e não sobreviveram em `validado`. */
export function chavesDesconhecidas(bruto: unknown, validado: unknown, caminho = ''): string[] {
  if (Array.isArray(bruto)) {
    if (!Array.isArray(validado)) return []
    return bruto.flatMap((item, i) => chavesDesconhecidas(item, validado[i], `${caminho}[${i}]`))
  }
  if (!ehObjeto(bruto) || !ehObjeto(validado)) return []
  const achadas: string[] = []
  for (const chave of Object.keys(bruto)) {
    const aqui = caminho === '' ? chave : `${caminho}.${chave}`
    if (!(chave in validado)) achadas.push(aqui)
    else achadas.push(...chavesDesconhecidas(bruto[chave], validado[chave], aqui))
  }
  return achadas
}

function ehObjeto(valor: unknown): valor is Record<string, unknown> {
  return typeof valor === 'object' && valor !== null && !Array.isArray(valor)
}
