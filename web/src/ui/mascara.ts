// Máscaras dos campos: o que a pessoa digita vira o formato que a tela mostra, sem ela digitar a pontuação.

/** Põe as barras da data sozinha: "19032024" vira "19/03/2024". Aceita colar com ou sem barras. */
export function mascararData(texto: string): string {
  const digitos = texto.replace(/\D/g, '').slice(0, 8)
  if (digitos.length <= 2) return digitos
  if (digitos.length <= 4) return `${digitos.slice(0, 2)}/${digitos.slice(2)}`
  return `${digitos.slice(0, 2)}/${digitos.slice(2, 4)}/${digitos.slice(4)}`
}

/** Código do SMS: só os 6 números, mesmo colado com espaço ou traço. */
export function mascararCodigo(texto: string): string {
  return texto.replace(/\D/g, '').slice(0, 6)
}

/**
 * Onde o cursor fica depois da máscara: logo depois do mesmo número de dígitos que havia antes dele.
 * Assim apagar ou digitar no meio da data não joga o cursor para o fim.
 */
export function cursorDepoisDaMascara(mascarado: string, digitosAntesDoCursor: number): number {
  if (digitosAntesDoCursor <= 0) return 0
  let vistos = 0
  for (let i = 0; i < mascarado.length; i += 1) {
    if (/\d/.test(mascarado[i] ?? '')) vistos += 1
    if (vistos === digitosAntesDoCursor) return i + 1
  }
  return mascarado.length
}

/** "19/03/2024" vira "2024-03-19". Devolve null para data incompleta ou que não existe (31/02). */
export function dataDigitadaParaIso(texto: string): string | null {
  const achado = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(texto.trim())
  if (!achado) return null
  const [, dd, mm, aaaa] = achado
  const dia = Number(dd)
  const mes = Number(mm)
  const ano = Number(aaaa)
  const data = new Date(Date.UTC(ano, mes - 1, dia))
  if (data.getUTCFullYear() !== ano || data.getUTCMonth() !== mes - 1 || data.getUTCDate() !== dia) return null
  return `${aaaa}-${mm}-${dd}`
}

/** "2024-03-19" vira "19/03/2024", para preencher o campo com a data que o leitor leu. */
export function isoParaDataDigitada(iso: string): string {
  const [ano, mes, dia] = iso.slice(0, 10).split('-')
  return `${dia ?? ''}/${mes ?? ''}/${ano ?? ''}`
}
