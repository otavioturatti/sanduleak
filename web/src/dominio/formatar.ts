const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

function doisDigitos(n: number): string {
  return String(n).padStart(2, '0')
}

/** "2026-11-16" (ou ISO completo) vira Date ao meio-dia local, para não trocar de dia por fuso. */
export function paraData(iso: string): Date {
  const [ano, mes, dia] = iso.slice(0, 10).split('-').map(Number)
  return new Date(ano ?? 1970, (mes ?? 1) - 1, dia ?? 1, 12)
}

export function isoLocal(d: Date): string {
  return `${d.getFullYear()}-${doisDigitos(d.getMonth() + 1)}-${doisDigitos(d.getDate())}`
}

export function hojeIso(): string {
  return isoLocal(new Date())
}

export function dataCurta(iso: string): string {
  const d = paraData(iso)
  return `${doisDigitos(d.getDate())}/${doisDigitos(d.getMonth() + 1)}/${d.getFullYear()}`
}

export function mesAno(d: Date): string {
  return `${MESES[d.getMonth()]}/${String(d.getFullYear()).slice(2)}`
}

/** Instante completo (com hora) em "16/11/2026 às 14:05". */
export function dataEHora(instante: string): string {
  const d = new Date(instante)
  return `${dataCurta(isoLocal(d))} às ${doisDigitos(d.getHours())}:${doisDigitos(d.getMinutes())}`
}

export function numero(valor: number, casas: number): string {
  return valor.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas })
}

/**
 * Um número digitado, lido como em português. `ambiguo`: um ponto seguido de exatamente três dígitos, sem vírgula
 * ("1.025", "7.200"). Em português o ponto é de milhar, mas o teclado decimal do telefone muitas vezes só tem o
 * ponto, e quem digita "1.025" pode querer 1,025. Quem recebe um ambíguo não escolhe: mostra as duas leituras e pergunta.
 */
export type NumeroDigitado = { tipo: 'numero'; valor: number } | { tipo: 'ambiguo'; decimal: number; milhar: number }

/** Grupos de milhar bem formados: o primeiro sem zero à esquerda ("1.250.000", nunca "0.125" nem "12.50"). */
const MILHAR = /^[1-9]\d{0,2}(?:\.\d{3})+$/

function semZeroNegativo(n: number): number | null {
  if (!Number.isFinite(n)) return null
  return n === 0 ? 0 : n
}

/**
 * Lê o que a pessoa digitou num campo de número. Devolve null se não for número.
 * - Vírgula é sempre o decimal ("14,5", ",5", "5,"); com vírgula, ponto só vale como milhar bem formado ("7.200,5").
 * - Zero à esquerda nunca abre milhar: "0.125" é 0,125.
 * - Dois ou mais grupos de três depois de pontos são milhar: "1.250.000".
 * - Um ponto com uma, duas, quatro ou mais casas é decimal: "5.1", "12.50", "1.0250"; também com quatro ou mais
 *   dígitos antes dele ("1234.567"), que não é milhar bem formado.
 * - Um ponto com exatamente três casas e de um a três dígitos antes, sem vírgula: ambíguo ("1.025", "250.000").
 * - Sinal de menos na frente vale (excesso de base "-2,1"). Espaços somem ("1 250").
 */
export function lerNumeroDigitado(texto: string): NumeroDigitado | null {
  let corpo = texto.replace(/\s/g, '')
  let sinal = 1
  if (corpo.startsWith('-') || corpo.startsWith('−')) {
    sinal = -1
    corpo = corpo.slice(1)
  }
  if (corpo === '' || !/\d/.test(corpo)) return null
  const numero = (inteiro: string, decimais: string): NumeroDigitado | null => {
    const valor = semZeroNegativo(sinal * Number(`${inteiro || '0'}.${decimais || '0'}`))
    return valor === null ? null : { tipo: 'numero', valor }
  }

  if (corpo.includes(',')) {
    const partes = /^([^,]*),(\d*)$/.exec(corpo)
    if (!partes) return null
    const [, antes = '', depois = ''] = partes
    if (/^\d*$/.test(antes)) return numero(antes, depois)
    if (MILHAR.test(antes)) return numero(antes.replace(/\./g, ''), depois)
    return null
  }
  if (/^\d+$/.test(corpo)) return numero(corpo, '')
  if (MILHAR.test(corpo) && corpo.split('.').length > 2) return numero(corpo.replace(/\./g, ''), '')
  const ponto = /^(\d*)\.(\d*)$/.exec(corpo)
  if (!ponto) return null
  const [, inteiro = '', decimais = ''] = ponto
  const ambiguo = decimais.length === 3 && /^[1-9]\d{0,2}$/.test(inteiro)
  if (!ambiguo) return numero(inteiro, decimais)
  const decimal = semZeroNegativo(sinal * Number(`${inteiro}.${decimais}`))
  const milhar = semZeroNegativo(sinal * Number(`${inteiro}${decimais}`))
  return decimal === null || milhar === null ? null : { tipo: 'ambiguo', decimal, milhar }
}

/**
 * Lê um número digitado em português ("14,5", "0,52", "1.250.000", "5.1"). Devolve null se não for número e também
 * quando o ponto deixa dúvida ("1.025"): quem precisa resolver essa dúvida usa `lerNumeroDigitado`.
 */
export function lerNumero(texto: string): number | null {
  const lido = lerNumeroDigitado(texto)
  return lido?.tipo === 'numero' ? lido.valor : null
}

/** O número sem ponto de milhar ("1025", "1,025"): onde o ponto deixaria dúvida, cada leitura sai sem ele. */
export function numeroSemMilhar(valor: number): string {
  return valor.toLocaleString('pt-BR', { useGrouping: false, maximumFractionDigits: 6 })
}

/** Quantas casas decimais o número precisa para aparecer inteiro (até 3). */
export function casasDe(valor: number): number {
  const texto = String(Math.round(valor * 1000) / 1000)
  const virgula = texto.indexOf('.')
  return virgula === -1 ? 0 : texto.length - virgula - 1
}

export function idade(nascimento: string, hoje = new Date()): string {
  const n = paraData(nascimento)
  let anos = hoje.getFullYear() - n.getFullYear()
  const fezAniversario =
    hoje.getMonth() > n.getMonth() || (hoje.getMonth() === n.getMonth() && hoje.getDate() >= n.getDate())
  if (!fezAniversario) anos -= 1
  return anos === 1 ? '1 ano' : `${anos} anos`
}

/** "Mãe do Theo" no meio da frase vira "mãe do Theo", sem mexer no nome próprio. */
export function minusculaInicial(texto: string): string {
  return texto.charAt(0).toLowerCase() + texto.slice(1)
}

export function plural(n: number, um: string, varios: string): string {
  return `${n} ${n === 1 ? um : varios}`
}

export function iniciais(nome: string): string {
  const partes = nome.replace(/^(Dra?\.|Prof\.?)\s+/i, '').split(/\s+/).filter(Boolean)
  const primeira = partes[0]?.[0] ?? ''
  const ultima = partes.length > 1 ? (partes[partes.length - 1]?.[0] ?? '') : ''
  return (primeira + ultima).toUpperCase()
}

/** "Benício Pedrassi Ervedal" vira "Benício": o primeiro nome, para as frases da tela. Sem artigo: o back não diz o gênero. */
export function primeiroNomeDe(nome: string): string {
  return nome.trim().split(/\s+/)[0] ?? nome
}

/**
 * A primeira letra sobe ("rotina" vira "Rotina"; "frases curtas" vira "Frases curtas"): o texto que a família ou a
 * escola escreveu, como título ou frase solta. Só a primeira letra muda.
 */
export function comMaiuscula(texto: string): string {
  return texto.charAt(0).toLocaleUpperCase('pt-BR') + texto.slice(1)
}

/** O laboratório no título do laudo: "Laboratório Quelvara de Análises Clínicas" vira "Laboratório Quelvara". */
export function laboratorioNoTitulo(laboratorio: string): string {
  return laboratorio.replace(/\s+de\s+an[aá]lises\s+cl[ií]nicas$/i, '')
}

/** No telefone cabe uma palavra: "Quelvara", para "Laudo Quelvara". */
export function laboratorioCurto(laboratorio: string): string {
  const semPrefixo = laboratorioNoTitulo(laboratorio).replace(/^laborat[oó]rio\s+/i, '')
  return semPrefixo.split(/\s+/)[0] ?? semPrefixo
}

/** "Laudo de exames, Laboratório Quelvara", ou só "Laudo de exames" sem o laboratório. */
export function tituloDoLaudo(laboratorio: string | null): string {
  return laboratorio ? `Laudo de exames, ${laboratorioNoTitulo(laboratorio)}` : 'Laudo de exames'
}
