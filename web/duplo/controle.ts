// Rotas de controle do duplo, fora de /api: só para desenvolvimento e teste. Não existem no back real.
//   POST /__duplo/reiniciar     { estado?, lacunas?, back? }  204, recria tudo
//   POST /__duplo/proximo-envio { cenario, recusa? }   204, o próximo envio de laudo segue o cenário
//   POST /__duplo/relogio       { avancarMs }          204, adianta o relógio do duplo
//   GET  /__duplo/caixa                                 avisos da caixa de saída, do mais novo ao mais antigo
//   GET  /__duplo/estado                                resumo para depuração
//   GET  /__duplo/pessoas                               as contas fictícias, com e-mail, celular e aparelho confiável
//   GET  /__duplo/entrar?pessoa=medica&destino=/criancas
//                                                       atalho de desenvolvimento: abre a sessão da pessoa e redireciona
//   POST /__duplo/laudo { cenario, pessoa?, childId?, ate? }
//                                                       201, um laudo já lido (ou conferido) do cenário, para abrir direto
import { RECUSAS } from '../contrato/codigos.ts'
import { CRIANCA, PESSOAS, cenarioPorNome, type ChaveDaPessoa } from './cenarios.ts'
import type { BackVivo, PedidoDeEnvio } from './contexto.ts'
import { ESTADOS, type NomeDoEstado } from './estado-inicial.ts'
import { json, semCorpo, type PedidoDoDuplo, type RespostaDoDuplo } from './http.ts'
import type { Aviso } from './tipos.ts'
import { instante } from './util.ts'

export interface PedidoDeLaudoPronto {
  cenario: string
  pessoa: ChaveDaPessoa
  childId: string
  ate: 'lido' | 'conferido'
}

export interface Painel {
  reiniciar(estado: NomeDoEstado | undefined, lacunas: boolean | undefined, back: BackVivo | undefined): void
  pedirProximoEnvio(pedido: PedidoDeEnvio): void
  avancar(ms: number): void
  avisos(): readonly Aviso[]
  resumo(): unknown
  /** O Set-Cookie de uma sessão nova da pessoa, como se ela tivesse entrado pelo aparelho confiável. */
  entrarComo(chave: ChaveDaPessoa): string | null
  /** Cria o laudo; devolve o que nasceu, ou o motivo da recusa. */
  criarLaudo(pedido: PedidoDeLaudoPronto): { documentId: string; childId: string; status: string } | string
}

function ehChaveDaPessoa(valor: unknown): valor is ChaveDaPessoa {
  return typeof valor === 'string' && Object.hasOwn(PESSOAS, valor)
}

/** Só caminho local: começa com uma barra e não com duas (nada de mandar para outro site). */
function destinoLocal(valor: string | null): string {
  return valor !== null && /^\/(?!\/)/.test(valor) ? valor : '/criancas'
}

function erro(status: number, mensagem: string): RespostaDoDuplo {
  return json(status, { erro: mensagem })
}

/** Corpo JSON opcional: vazio vale como {}. */
function lerObjeto(pedido: PedidoDoDuplo): Record<string, unknown> | null {
  if (pedido.corpo.length === 0) return {}
  try {
    const valor: unknown = JSON.parse(Buffer.from(pedido.corpo).toString('utf8'))
    return typeof valor === 'object' && valor !== null && !Array.isArray(valor) ? (valor as Record<string, unknown>) : null
  } catch {
    return null
  }
}

export function atenderControle(pedido: PedidoDoDuplo, caminho: string, painel: Painel): RespostaDoDuplo {
  const metodo = pedido.metodo.toUpperCase()
  const rota = `${metodo} ${caminho.replace(/\/+$/, '')}`

  if (rota === 'GET /__duplo/caixa') {
    const items = [...painel.avisos()]
      .reverse()
      .map((a) => ({ arquivo: a.arquivo, para: a.para, texto: a.texto, criadoEm: instante(a.criadoEm) }))
    return json(200, { items })
  }
  if (rota === 'GET /__duplo/estado') return json(200, painel.resumo())
  if (rota === 'GET /__duplo/pessoas') {
    const items = Object.entries(PESSOAS).map(([chave, p]) => ({
      chave,
      nome: p.nome,
      email: p.email,
      celular: p.celular,
      tipoDeConta: p.tipoDeConta,
      perfil: p.perfil,
      aparelhoConfiavel: p.aparelhoConfiavel,
    }))
    return json(200, { items })
  }
  if (rota === 'GET /__duplo/entrar') {
    const consulta = new URL(pedido.caminho, 'http://duplo.invalid').searchParams
    const chave = consulta.get('pessoa')
    if (!ehChaveDaPessoa(chave)) return erro(400, `Diga a pessoa em "pessoa": ${Object.keys(PESSOAS).join(', ')}.`)
    const cookie = painel.entrarComo(chave)
    if (cookie === null) return erro(404, 'Essa pessoa não existe neste estado.')
    return semCorpo(302, { 'set-cookie': cookie, location: destinoLocal(consulta.get('destino')), 'cache-control': 'no-store' })
  }

  const corpo = metodo === 'POST' ? lerObjeto(pedido) : null
  if (rota === 'POST /__duplo/reiniciar') {
    if (corpo === null) {
      return erro(400, 'Corpo precisa ser um objeto JSON: { "estado"?: string, "lacunas"?: boolean, "back"?: "dev" | "demonstracao" }.')
    }
    const { estado, lacunas, back } = corpo
    if (estado !== undefined && !(ESTADOS as readonly unknown[]).includes(estado)) {
      return erro(400, `Estado desconhecido. Use um destes: ${ESTADOS.join(', ')}.`)
    }
    if (lacunas !== undefined && typeof lacunas !== 'boolean') return erro(400, '"lacunas" precisa ser verdadeiro ou falso.')
    if (back !== undefined && back !== 'dev' && back !== 'demonstracao') return erro(400, '"back" precisa ser "dev" ou "demonstracao".')
    painel.reiniciar(estado as NomeDoEstado | undefined, lacunas, back as BackVivo | undefined)
    return semCorpo(204)
  }
  if (rota === 'POST /__duplo/proximo-envio') {
    if (corpo === null || typeof corpo['cenario'] !== 'string' || cenarioPorNome(corpo['cenario']) === null) {
      return erro(400, 'Diga um cenário conhecido em "cenario" (lista em duplo/cenarios.ts).')
    }
    const recusa = corpo['recusa']
    if (recusa !== undefined && !(RECUSAS as readonly unknown[]).includes(recusa)) {
      return erro(400, `"recusa" precisa ser um destes códigos: ${RECUSAS.join(', ')}.`)
    }
    painel.pedirProximoEnvio({ cenario: corpo['cenario'], recusa: typeof recusa === 'string' ? recusa : null })
    return semCorpo(204)
  }
  if (rota === 'POST /__duplo/laudo') {
    if (corpo === null || typeof corpo['cenario'] !== 'string') {
      return erro(400, 'Diga o cenário em "cenario" (lista em duplo/cenarios.ts); "pessoa", "childId" e "ate" são opcionais.')
    }
    const pessoa = corpo['pessoa'] ?? 'familia'
    const childId = corpo['childId'] ?? CRIANCA.childId
    const ate = corpo['ate'] ?? 'lido'
    if (!ehChaveDaPessoa(pessoa)) return erro(400, `"pessoa" precisa ser uma destas: ${Object.keys(PESSOAS).join(', ')}.`)
    if (typeof childId !== 'string') return erro(400, '"childId" precisa ser texto.')
    if (ate !== 'lido' && ate !== 'conferido') return erro(400, '"ate" precisa ser "lido" ou "conferido".')
    const criado = painel.criarLaudo({ cenario: corpo['cenario'], pessoa, childId, ate })
    return typeof criado === 'string' ? erro(400, criado) : json(201, criado)
  }
  if (rota === 'POST /__duplo/relogio') {
    const avancar = corpo?.['avancarMs']
    if (typeof avancar !== 'number' || !Number.isFinite(avancar) || avancar < 0) {
      return erro(400, 'Diga quanto avançar, em milissegundos, em "avancarMs" (número maior ou igual a zero).')
    }
    painel.avancar(avancar)
    return semCorpo(204)
  }
  return erro(404, 'Rota de controle desconhecida.')
}
