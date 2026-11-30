// Comandos para o servidor falso do back (duplo), pelas rotas de controle dele (fora de /api).
// Só existem no duplo: contra o back real, os testes que dependem disto são pulados.
// A interface está descrita em duplo/LEIA.md: reiniciar, próximo envio, relógio, caixa de saída, estado, laudo pronto
// e as contas. Para entrar com uma pessoa na página, veja ./entrar.ts.

export const ENDERECO_DO_DUPLO = process.env.DUPLO_URL ?? `http://127.0.0.1:${process.env.PORTA_DUPLO ?? 8180}`

/**
 * Contra o back real (E2E_BACK_REAL=1) o servidor falso não sobe e o Vite não repassa /__duplo. Em vez de um erro de
 * rede sem explicação, o atalho diz o que falta: o roteiro que chegou aqui precisa pular com a guarda de backReal
 * (`test.skip(backReal, ...)` no beforeEach, como em entrar.spec.ts).
 */
export function soNoServidorFalso(atalho: string): void {
  if (process.env.E2E_BACK_REAL === '1') {
    throw new Error(`"${atalho}" só existe no servidor falso. Com E2E_BACK_REAL=1, este roteiro precisa pular (test.skip(backReal, ...)).`)
  }
}

/** Um aviso que o back mandaria por e-mail ou SMS, gravado na caixa de saída. */
export interface Aviso {
  arquivo: string
  para: string
  texto: string
  criadoEm: string
}

async function controlar(caminho: string, corpo?: unknown): Promise<Response> {
  soNoServidorFalso(`/__duplo/${caminho}`)
  const resposta = await fetch(`${ENDERECO_DO_DUPLO}/__duplo/${caminho}`, {
    method: corpo === undefined ? 'GET' : 'POST',
    headers: corpo === undefined ? {} : { 'Content-Type': 'application/json' },
    body: corpo === undefined ? undefined : JSON.stringify(corpo),
  })
  if (!resposta.ok) throw new Error(`O duplo respondeu ${resposta.status} em /__duplo/${caminho}`)
  return resposta
}

/**
 * Recria todo o estado do duplo. `estado`: "base" (padrão) ou "vazio". `lacunas`: liga os campos que o back ainda não
 * tem (padrão: ligadas, o back corrigido); `false` imita o back de hoje.
 */
export async function reiniciar(opcoes: { estado?: 'base' | 'vazio'; lacunas?: boolean } = {}): Promise<void> {
  await controlar('reiniciar', opcoes)
}

/** O próximo envio de laudo segue este cenário (nomes em duplo/cenarios.ts). */
export async function proximoEnvio(cenario: string): Promise<void> {
  await controlar('proximo-envio', { cenario })
}

/** Avança o relógio do duplo, para a leitura andar sem esperar. */
export async function avancarRelogio(ms: number): Promise<void> {
  await controlar('relogio', { avancarMs: ms })
}

/** Avisos da caixa de saída, do mais novo para o mais antigo. */
export async function caixaDeSaida(): Promise<Aviso[]> {
  const corpo = (await (await controlar('caixa')).json()) as { items: Aviso[] }
  return corpo.items
}

/** Espera chegar um aviso para o contato (e-mail ou celular) depois de `desde` e devolve o mais novo. */
export async function esperarAviso(para: string, desde: Date, limiteMs = 10_000): Promise<Aviso> {
  const fim = Date.now() + limiteMs
  for (;;) {
    const aviso = (await caixaDeSaida()).find(
      (a) => a.para.toLowerCase() === para.toLowerCase() && new Date(a.criadoEm) >= desde,
    )
    if (aviso) return aviso
    if (Date.now() > fim) throw new Error(`Nenhum aviso para ${para} chegou em ${limiteMs} ms`)
    await new Promise((pronto) => setTimeout(pronto, 200))
  }
}

/** O token do link de entrada: o back escreve o link com "#t=<token>". */
export function tokenDoLink(texto: string): string {
  const achado = /#t=([A-Za-z0-9_-]+)/.exec(texto)
  if (!achado?.[1]) throw new Error('O aviso não traz um link de entrada')
  return achado[1]
}

/** O código de 6 dígitos de um SMS (código de aparelho ou código do dia). */
export function codigoDoAviso(texto: string): string {
  const achado = /\b(\d{6})\b/.exec(texto)
  if (!achado?.[1]) throw new Error('O aviso não traz um código de 6 dígitos')
  return achado[1]
}

export interface LaudoPronto {
  documentId: string
  childId: string
  status: string
}

/**
 * Sobe um cenário: um laudo já lido (ou já conferido por quem enviou) do cenário pedido, para a tela abrir direto em
 * /c/:childId/laudo/:documentId. Padrões: enviado pela família, para o Benício, até "lido".
 * Cenários em duplo/cenarios.ts (cena, unidade, pagina-inteira, tudo-certo, sem-data, nome-diferente, sem-leitura...).
 */
export async function criarLaudo(pedido: {
  cenario: string
  pessoa?: string
  childId?: string
  ate?: 'lido' | 'conferido'
}): Promise<LaudoPronto> {
  const resposta = await fetch(`${ENDERECO_DO_DUPLO}/__duplo/laudo`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(pedido),
  })
  if (resposta.status !== 201) throw new Error(`O duplo não criou o laudo (${resposta.status}): ${await resposta.text()}`)
  return (await resposta.json()) as LaudoPronto
}

/** As contas fictícias do duplo, com e-mail, celular e o aparelho confiável de cada uma. */
export async function pessoasDoDuplo(): Promise<{ chave: string; email: string; celular: string; aparelhoConfiavel: string }[]> {
  const corpo = (await (await controlar('pessoas')).json()) as {
    items: { chave: string; email: string; celular: string; aparelhoConfiavel: string }[]
  }
  return corpo.items
}
