// Liga o núcleo do duplo ao node:http. Uso (de dentro de web/): npm run duplo
// Variáveis: PORTA_DUPLO ou DUPLO_PORTA (8180), PORTA_FRONT (5173) ou DUPLO_ORIGEM (http://localhost:5173),
// DUPLO_CAIXA (duplo/.caixa-de-saida),
// DUPLO_VELOCIDADE (1), DUPLO_LIMITE_LOGIN (300), DUPLO_LACUNAS (ligado; 0 desliga), DUPLO_ESTADO (base),
// DUPLO_COOKIE_SEGURO (desligado; 1 liga o atributo Secure). Detalhes em duplo/LEIA.md.
import { mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createServer, type IncomingMessage } from 'node:http'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { ESTADOS, type NomeDoEstado } from './estado-inicial.ts'
import { LAUDO_MAXIMO } from './rotas/documentos.ts'
import { criarNucleo } from './nucleo.ts'
import type { Aviso } from './tipos.ts'

const PASTA_DO_DUPLO = fileURLToPath(new URL('.', import.meta.url))
const ambiente = process.env

function numeroPositivo(nome: string, padrao: number): number {
  const valor = ambiente[nome]
  if (valor === undefined || valor.trim() === '') return padrao
  const numero = Number(valor)
  if (!Number.isFinite(numero) || numero <= 0) throw new Error(`${nome} precisa ser um número maior que zero.`)
  return numero
}

// PORTA_DUPLO e PORTA_FRONT são as mesmas que o Vite e o Playwright leem; DUPLO_PORTA e DUPLO_ORIGEM, se vierem, valem mais.
const porta = numeroPositivo('DUPLO_PORTA', numeroPositivo('PORTA_DUPLO', 8180))
const origem = ambiente['DUPLO_ORIGEM'] ?? `http://localhost:${numeroPositivo('PORTA_FRONT', 5173)}`
// Fora da porta padrão, cada servidor falso grava numa subpasta própria: ao subir ele esvazia a caixa, e não deve
// apagar os avisos de outro que roda ao mesmo tempo em outra porta.
const caixa = resolve(
  ambiente['DUPLO_CAIXA'] ?? join(PASTA_DO_DUPLO, '.caixa-de-saida', ...(porta === 8180 ? [] : [`porta-${porta}`])),
)
const velocidade = numeroPositivo('DUPLO_VELOCIDADE', 1)
const limiteLogin = numeroPositivo('DUPLO_LIMITE_LOGIN', 300)
const lacunas = ambiente['DUPLO_LACUNAS'] !== '0'
// Com as lacunas desligadas: "dev" imita o back da dev (d4f1cdb); "demonstracao", o origin/arthur-correcoes-back.
const back = ambiente['DUPLO_BACK'] ?? 'dev'
if (back !== 'dev' && back !== 'demonstracao') throw new Error(`DUPLO_BACK desconhecido: ${back}`)
const cookieSeguro = ambiente['DUPLO_COOKIE_SEGURO'] === '1'
const estadoPedido = ambiente['DUPLO_ESTADO'] ?? 'base'
if (!(ESTADOS as readonly string[]).includes(estadoPedido)) throw new Error(`DUPLO_ESTADO desconhecido: ${estadoPedido}`)

/** As imagens do acervo e as miniaturas delas ("miniaturas/<nome>"), lidas uma vez. */
function lerAcervo(): Record<string, Uint8Array> {
  const pasta = join(PASTA_DO_DUPLO, 'acervo')
  const imagens: Record<string, Uint8Array> = {}
  for (const nome of readdirSync(pasta)) if (nome.endsWith('.png')) imagens[nome] = readFileSync(join(pasta, nome))
  for (const nome of readdirSync(join(pasta, 'miniaturas'))) {
    if (nome.endsWith('.png')) imagens[`miniaturas/${nome}`] = readFileSync(join(pasta, 'miniaturas', nome))
  }
  return imagens
}

/** Só apaga os arquivos que o próprio duplo grava (mesmo padrão de nome do back). */
function esvaziarCaixa(): void {
  mkdirSync(caixa, { recursive: true })
  for (const nome of readdirSync(caixa)) if (/^\d{17}-[0-9a-f]{32}\.txt$/.test(nome)) rmSync(join(caixa, nome))
}

/** Mesmo formato do FileNotificationSender do back. */
function gravarAviso(aviso: Aviso): void {
  mkdirSync(caixa, { recursive: true })
  writeFileSync(join(caixa, aviso.arquivo), `canal: ${aviso.canal}\npara: ${aviso.para}\n\n${aviso.texto}\n`, 'utf8')
}

const nucleo = criarNucleo({
  relogio: () => Date.now(),
  imagens: lerAcervo(),
  origem,
  velocidade,
  limiteLogin,
  lacunas,
  back,
  cookieSeguro,
  estado: estadoPedido as NomeDoEstado,
  aoAvisar: gravarAviso,
  aoReiniciar: esvaziarCaixa,
})
esvaziarCaixa()

/** Lê o corpo inteiro, guardando no máximo um pouco acima do teto do laudo (o resto é lido e descartado). */
function lerCorpo(pedido: IncomingMessage): Promise<Uint8Array> {
  const teto = LAUDO_MAXIMO + 1_048_576
  return new Promise((aceitar, recusar) => {
    const pedacos: Buffer[] = []
    let guardado = 0
    pedido.on('data', (pedaco: Buffer) => {
      if (guardado + pedaco.length <= teto) {
        pedacos.push(pedaco)
        guardado += pedaco.length
      }
    })
    pedido.on('end', () => aceitar(Buffer.concat(pedacos)))
    pedido.on('error', recusar)
  })
}

const servidor = createServer((pedido, resposta) => {
  lerCorpo(pedido)
    .then((corpo) => {
      const saida = nucleo.atender({
        metodo: pedido.method ?? 'GET',
        caminho: pedido.url ?? '/',
        cabecalhos: pedido.headers,
        corpo,
        endereco: pedido.socket.remoteAddress ?? 'desconhecido',
      })
      const cabecalhos = { ...saida.cabecalhos }
      if (saida.status !== 204 && saida.status !== 304) cabecalhos['content-length'] = String(saida.corpo.length)
      resposta.writeHead(saida.status, cabecalhos)
      resposta.end(Buffer.from(saida.corpo))
    })
    .catch((erro: unknown) => {
      console.error('duplo: erro ao atender', erro)
      if (!resposta.headersSent) resposta.writeHead(500, { 'content-type': 'application/problem+json' })
      resposta.end(JSON.stringify({ title: 'An error occurred while processing your request.', status: 500 }))
    })
})

servidor.listen(porta, '127.0.0.1', () => {
  console.log(`Duplo do back em http://127.0.0.1:${porta} (origem aceita: ${origem}; estado: ${estadoPedido}; lacunas: ${lacunas ? 'ligadas' : `desligadas, como o back ${back === 'dev' ? 'da dev' : 'da demonstração'}`})`)
  console.log(`Caixa de saída: ${caixa}`)
  console.log(`Para entrar em desenvolvimento: ${origem}/__duplo/entrar?pessoa=medica (familia, profissional, escola, nova)`)
})
