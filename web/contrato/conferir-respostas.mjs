// Confere respostas REAIS do back, gravadas num arquivo, contra o contrato do front.
// Cada linha do arquivo é um JSON: { quem, metodo, caminho, status, corpo, bytes }.
// O arquivo sai de uma rodada do roteiro de ponta a ponta do back com um gravador por fora
// (ver sessao/continuar-daqui.md, "Front contra o back real").
//
// Uso, de dentro de web/:
//   node contrato/conferir-respostas.mjs <arquivo.jsonl>              confere
//   node contrato/conferir-respostas.mjs <arquivo.jsonl> --exemplos   confere e guarda um exemplo por rota e
//                                                                     status em contrato/exemplos/
// Só dado fictício entra nos exemplos: o roteiro cria as contas e usa os laudos fictícios do simulador.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import * as v from 'valibot'
import { ERROS, PREFIXO_DE_ERRO } from './codigos.ts'
import { chavesDesconhecidas } from './estrito.ts'
import { ROTAS } from './rotas.ts'

const arquivo = process.argv[2]
if (!arquivo) {
  console.error('Diga o arquivo de respostas: node contrato/conferir-respostas.mjs <arquivo.jsonl>')
  process.exit(2)
}
const guardarExemplos = process.argv.includes('--exemplos')
const PASTA_DE_EXEMPLOS = fileURLToPath(new URL('./exemplos/', import.meta.url))

/** Cada rota do contrato vira uma expressão que reconhece o caminho, sem o prefixo /api/v1. */
const rotas = Object.entries(ROTAS).map(([nome, rota]) => ({
  nome,
  rota,
  expressao: new RegExp('^' + rota.caminho.replace(/\{\w+\}/g, '[^/]+') + '$'),
}))

function acharRota(metodo, caminho) {
  return rotas.find((r) => r.rota.metodo === metodo && r.expressao.test(caminho)) ?? null
}

const respostas = readFileSync(arquivo, 'utf8')
  .split('\n')
  .filter((linha) => linha.trim() !== '')
  .map((linha) => JSON.parse(linha))

const problemas = []
const foraDoContrato = new Map()
const vistas = new Map()
const exemplos = new Map()
let conferidas = 0

for (const r of respostas) {
  const achada = acharRota(r.metodo, r.caminho)
  if (achada === null) {
    // Rota que o front ainda não usa (convites, concessões, fila do time): fica só anotada.
    const chave = `${r.metodo} ${r.caminho.replace(/[0-9a-f]{8}-[0-9a-f-]{27}/g, '{id}').replace(/\/[A-Za-z0-9_-]{30,}/g, '/{token}')}`
    foraDoContrato.set(chave, (foraDoContrato.get(chave) ?? 0) + 1)
    continue
  }
  const { nome, rota } = achada
  const marca = `${nome} ${r.status}`
  vistas.set(marca, (vistas.get(marca) ?? 0) + 1)

  if (Object.hasOwn(rota.respostas, r.status)) {
    const esperado = rota.respostas[r.status]
    if (esperado === null) {
      if (r.corpo !== null) problemas.push(`${marca}: o contrato espera resposta sem corpo e veio corpo.`)
    } else if (esperado === 'png' || esperado === 'pdf') {
      if (!(r.bytes > 0)) problemas.push(`${marca}: o contrato espera um arquivo e não veio conteúdo.`)
    } else {
      const validado = v.safeParse(esperado, r.corpo)
      if (!validado.success) {
        const onde = validado.issues.map((p) => `${v.getDotPath(p) ?? '(raiz)'}: ${p.message}`).slice(0, 4)
        problemas.push(`${marca}: a resposta não passa no esquema. ${onde.join(' | ')}`)
      } else {
        const sobras = chavesDesconhecidas(r.corpo, validado.output)
        if (sobras.length > 0) problemas.push(`${marca}: campos que o contrato não conhece: ${[...new Set(sobras.map((s) => s.replace(/\[\d+\]/g, '[]')))].join(', ')}`)
      }
      if (!exemplos.has(marca) || tamanho(r.corpo) > tamanho(exemplos.get(marca))) exemplos.set(marca, r.corpo)
    }
    conferidas += 1
    continue
  }

  // Erro: confere o código e o status contra a tabela ERROS. 401, 404 e 429 valem para toda rota.
  const tipo = typeof r.corpo?.type === 'string' ? r.corpo.type : null
  if (tipo !== null && tipo.startsWith(PREFIXO_DE_ERRO)) {
    const codigo = tipo.slice(PREFIXO_DE_ERRO.length)
    if (!Object.hasOwn(ERROS, codigo)) problemas.push(`${marca}: código de erro fora do contrato: ${codigo}.`)
    else if (ERROS[codigo] !== r.status) problemas.push(`${marca}: "${codigo}" veio com ${r.status}; o contrato diz ${ERROS[codigo]}.`)
    else if (codigo !== 'nao_encontrado' && codigo !== 'origem_invalida' && !rota.erros.includes(codigo)) {
      problemas.push(`${marca}: a rota devolveu "${codigo}", que não está na lista de erros dela em rotas.ts.`)
    }
    conferidas += 1
  } else if (![401, 404, 429].includes(r.status)) {
    problemas.push(`${marca}: status ${r.status} sem código do back e fora do previsto.`)
  } else {
    conferidas += 1
  }
}

function tamanho(corpo) {
  return JSON.stringify(corpo).length
}

if (guardarExemplos) {
  mkdirSync(PASTA_DE_EXEMPLOS, { recursive: true })
  for (const [marca, corpo] of exemplos) {
    const [nome, status] = marca.split(' ')
    writeFileSync(`${PASTA_DE_EXEMPLOS}${nome}.${status}.json`, JSON.stringify(corpo, null, 2) + '\n', 'utf8')
  }
  console.log(`${exemplos.size} exemplos gravados em contrato/exemplos/.`)
}

const semResposta = Object.entries(ROTAS)
  .filter(([nome, rota]) => !rota.lacuna && ![...vistas.keys()].some((marca) => marca.startsWith(nome + ' ')))
  .map(([nome]) => nome)

console.log(`${respostas.length} respostas lidas; ${conferidas} de rotas do contrato conferidas.`)
console.log('Rotas e status vistos: ' + [...vistas].map(([marca, n]) => `${marca} (${n})`).join(', '))
if (semResposta.length > 0) console.log('Rotas do contrato sem nenhuma resposta nesta gravação: ' + semResposta.join(', '))
if (foraDoContrato.size > 0) console.log('Rotas do back que o front ainda não usa: ' + [...foraDoContrato.keys()].join(', '))
if (problemas.length > 0) {
  console.error(`\nO contrato e as respostas reais não batem em ${problemas.length} ponto(s):`)
  for (const problema of [...new Set(problemas)]) console.error(`- ${problema}`)
  process.exit(1)
}
console.log('\nTodas as respostas gravadas passam no contrato.')
