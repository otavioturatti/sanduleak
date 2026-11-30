// O que as abas do mesmo navegador dividem sobre a sessão: o instante do último uso (para a saída por falta de uso
// valer para todas) e o aviso de que a conta saiu ou entrou em outra aba.
//
// No armazenamento do navegador vai só o instante do último uso: um número, sem nada da pessoa nem da criança. O
// aviso entre abas vai pelo BroadcastChannel, que não guarda nada. O que o front deixa no navegador é isto, o
// identificador do aparelho (sessao/aparelho.ts) e, no armazenamento da aba, as posições de rolagem que o roteador
// guarda por chave de navegação (`react-router-scroll-positions`, do <ScrollRestoration />): números, sem dado de
// ninguém.

/** O nome no armazenamento do navegador. Também lido pelos roteiros de ponta a ponta. */
export const CHAVE_DO_ULTIMO_USO = 'sdlk_ultimo_uso'
const CANAL = 'sdlk_sessao'

/** Uma escrita por segundo basta: o relógio fecha depois de minutos, e cada tecla não precisa ir ao disco. */
export const INTERVALO_ENTRE_ESCRITAS_MS = 1000

export interface ArmazenamentoDoUso {
  getItem(chave: string): string | null
  setItem(chave: string, valor: string): void
  removeItem(chave: string): void
}

function armazenamentoPadrao(): ArmazenamentoDoUso | undefined {
  try {
    return typeof localStorage === 'undefined' ? undefined : localStorage
  } catch {
    // Armazenamento bloqueado: cada aba conta o próprio uso.
    return undefined
  }
}

/** O último uso gravado por qualquer aba. Zero quando não há nada gravado ou o valor não é um instante. */
export function lerUltimoUso(armazenamento: ArmazenamentoDoUso | undefined = armazenamentoPadrao()): number {
  try {
    const valor = Number(armazenamento?.getItem(CHAVE_DO_ULTIMO_USO))
    return Number.isFinite(valor) && valor > 0 ? valor : 0
  } catch {
    return 0
  }
}

export function gravarUltimoUso(instante: number, armazenamento: ArmazenamentoDoUso | undefined = armazenamentoPadrao()): void {
  try {
    armazenamento?.setItem(CHAVE_DO_ULTIMO_USO, String(Math.round(instante)))
  } catch {
    // Sem gravar, as outras abas não ficam sabendo deste uso; esta aba continua contando o dela.
  }
}

/** Ao sair, o instante some: a próxima conta começa do zero. */
export function esquecerUltimoUso(armazenamento: ArmazenamentoDoUso | undefined = armazenamentoPadrao()): void {
  try {
    armazenamento?.removeItem(CHAVE_DO_ULTIMO_USO)
  } catch {
    // Nada a fazer: o valor é só um instante, sem dado de ninguém.
  }
}

/**
 * O uso de uma aba, contado junto com o das outras. O uso desta aba vale na hora (`usar`); o das outras chega pelo
 * armazenamento. O último uso é o mais recente dos dois: uma aba parada não fecha a entrada enquanto outra está em uso.
 */
export class UsoEntreAbas {
  private local: number
  private ultimaEscrita = 0
  private readonly armazenamento: ArmazenamentoDoUso | undefined
  private readonly agora: () => number

  constructor(opcoes: { armazenamento?: ArmazenamentoDoUso; agora?: () => number } = {}) {
    this.armazenamento = 'armazenamento' in opcoes ? opcoes.armazenamento : armazenamentoPadrao()
    this.agora = opcoes.agora ?? Date.now
    // Abrir a aba é uso: quem abriu está ali.
    this.local = this.agora()
    this.gravar(this.local)
  }

  /** Um toque ou uma tecla nesta aba. */
  usar(): void {
    this.local = this.agora()
    if (this.local - this.ultimaEscrita >= INTERVALO_ENTRE_ESCRITAS_MS) this.gravar(this.local)
  }

  /** "Continuar aqui": vale para todas as abas na hora, sem esperar o intervalo entre escritas. */
  continuar(): void {
    this.local = this.agora()
    this.gravar(this.local)
  }

  /**
   * O uso mais recente desta aba e das outras. Um instante no futuro (o relógio da máquina voltou, ou alguém gravou um
   * valor) vale como agora e é regravado: senão a conta sem uso daria zero até o relógio alcançar, e a entrada da
   * escola não fecharia mais.
   */
  ultimoUso(): number {
    const agora = this.agora()
    if (this.local > agora) this.local = agora
    let guardado = lerUltimoUso(this.armazenamento)
    if (guardado > agora) {
      this.gravar(agora)
      guardado = agora
    }
    return Math.max(this.local, guardado)
  }

  semUsoHaMs(): number {
    return Math.max(0, this.agora() - this.ultimoUso())
  }

  private gravar(instante: number): void {
    this.ultimaEscrita = instante
    gravarUltimoUso(instante, this.armazenamento)
  }
}

/** Avisa quando outra aba gravou um uso. Devolve a função que para de ouvir. */
export function ouvirUsoDeOutraAba(aoMudar: () => void): () => void {
  if (typeof window === 'undefined') return () => undefined
  const aoGuardar = (evento: StorageEvent) => {
    if (evento.key === CHAVE_DO_ULTIMO_USO || evento.key === null) aoMudar()
  }
  window.addEventListener('storage', aoGuardar)
  return () => window.removeEventListener('storage', aoGuardar)
}

/** O que uma aba conta às outras: a conta saiu (por "Sair", por falta de uso ou por um 401), ou outra conta entrou. */
export type AvisoEntreAbas = 'saiu' | 'entrou'

/**
 * Um objeto de canal só por aba, para contar e para ouvir. O BroadcastChannel entrega a mensagem a todo objeto com o
 * mesmo nome, menos o que a mandou: com o mesmo objeto nas duas pontas, a aba não ouve o que ela mesma contou (um
 * objeto novo só para contar faria a própria aba ouvir "saiu" e encerrar a sessão de novo, com outro motivo).
 */
let canalDaAba: BroadcastChannel | null | undefined

function canal(): BroadcastChannel | null {
  if (canalDaAba !== undefined) return canalDaAba
  try {
    canalDaAba = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel(CANAL)
  } catch {
    canalDaAba = null
  }
  return canalDaAba
}

/** Só para teste: fecha o canal desta aba (o próximo uso abre outro). */
export function fecharCanalDaAba(): void {
  canalDaAba?.close()
  canalDaAba = undefined
}

/** Conta às outras abas. Sem BroadcastChannel, cada aba descobre sozinha no próximo pedido (que volta 401). */
export function avisarOutrasAbas(aviso: AvisoEntreAbas): void {
  canal()?.postMessage(aviso)
}

/** Ouve o que as outras abas contam (o que esta aba conta não volta para ela). Devolve a função que para de ouvir. */
export function ouvirOutrasAbas(aoOuvir: (aviso: AvisoEntreAbas) => void): () => void {
  const deAbas = canal()
  if (!deAbas) return () => undefined
  const aoReceber = (evento: MessageEvent<unknown>) => {
    if (evento.data === 'saiu' || evento.data === 'entrou') aoOuvir(evento.data)
  }
  deAbas.addEventListener('message', aoReceber)
  return () => deAbas.removeEventListener('message', aoReceber)
}
