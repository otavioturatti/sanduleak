import { describe, expect, it, vi } from 'vitest'
import { PREFIXO_DE_ERRO } from '../../contrato/codigos.ts'
import { ErroDaApi } from './erros.ts'
import { criarPorta } from './http.ts'

const CRIANCA = '0193a5b2-7c1e-7d3a-9f00-000000000001'
const DOCUMENTO = '0193a5b2-7c1e-7d3a-9f00-000000000002'

function json(status: number, corpo: unknown, tipo = 'application/json'): Response {
  return new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': tipo } })
}

function problema(status: number, codigo: string): Response {
  return json(status, { type: PREFIXO_DE_ERRO + codigo, title: 'Texto do back', status }, 'application/problem+json')
}

/** Um `fetch` falso que responde sempre a mesma coisa e guarda o que recebeu. */
function falso(resposta: () => Response | Promise<Response>) {
  const chamadas: { url: string; inicio: RequestInit }[] = []
  const buscar: typeof fetch = async (entrada, inicio) => {
    chamadas.push({ url: String(entrada), inicio: inicio ?? {} })
    return resposta()
  }
  return { buscar, chamadas }
}

async function falha(promessa: Promise<unknown>): Promise<ErroDaApi> {
  try {
    await promessa
  } catch (erro) {
    if (erro instanceof ErroDaApi) return erro
    throw erro
  }
  throw new Error('era para falhar')
}

describe('pedido', () => {
  it('monta o caminho com o prefixo, os parâmetros e a consulta', async () => {
    const { buscar, chamadas } = falso(() => json(200, { items: [], nextCursor: null }))
    await criarPorta({ buscar }).pedir('linhaDoTempo', {
      parametros: { childId: CRIANCA },
      consulta: { cursor: 'abc/=', limite: undefined },
    })
    expect(chamadas[0]?.url).toBe(`/api/v1/children/${CRIANCA}/timeline?cursor=abc%2F%3D`)
    expect(chamadas[0]?.inicio.method).toBe('GET')
    expect(chamadas[0]?.inicio.credentials).toBe('same-origin')
  })

  it('manda objeto como JSON', async () => {
    const { buscar, chamadas } = falso(() => new Response(null, { status: 202 }))
    await criarPorta({ buscar }).pedir('pedirLink', { corpo: { email: 'a@exemplo.test', celular: '+5500000000001' } })
    expect(chamadas[0]?.inicio.body).toBe('{"email":"a@exemplo.test","celular":"+5500000000001"}')
    expect(new Headers(chamadas[0]?.inicio.headers).get('Content-Type')).toBe('application/json')
  })

  it('manda arquivo como está, com o tipo dele', async () => {
    const { buscar, chamadas } = falso(() => json(202, { documentId: DOCUMENTO, status: 'recebido' }))
    const arquivo = new Blob(['%PDF-1.7 fictício'], { type: 'application/pdf' })
    const resposta = await criarPorta({ buscar }).pedir('enviarDocumento', {
      parametros: { childId: CRIANCA },
      corpo: arquivo,
    })
    expect(chamadas[0]?.inicio.body).toBe(arquivo)
    expect(new Headers(chamadas[0]?.inicio.headers).get('Content-Type')).toBe('application/pdf')
    expect(resposta.corpo.documentId).toBe(DOCUMENTO)
  })

  it('não põe Content-Type em formulário, para o navegador pôr o limite das partes', async () => {
    const { buscar, chamadas } = falso(() => json(201, { childId: CRIANCA, vinculo: 'pendente' }))
    await criarPorta({ buscar }).pedir('criarHistorico', { corpo: new FormData() })
    expect(new Headers(chamadas[0]?.inicio.headers).has('Content-Type')).toBe(false)
  })
})

describe('resposta de sucesso', () => {
  it('distingue os status previstos da mesma rota', async () => {
    const aparelhoNovo = falso(() => json(202, { precisaCodigo: true, canal: 'sms' }))
    const a = await criarPorta({ buscar: aparelhoNovo.buscar }).pedir('confirmarLink', {
      corpo: { token: 't', deviceId: 'd' },
    })
    expect(a).toEqual({ status: 202, corpo: { precisaCodigo: true, canal: 'sms' } })

    const conhecido = falso(() => new Response(null, { status: 204 }))
    const b = await criarPorta({ buscar: conhecido.buscar }).pedir('confirmarLink', {
      corpo: { token: 't', deviceId: 'd' },
    })
    expect(b).toEqual({ status: 204, corpo: null })
  })

  it('devolve a imagem da página como arquivo', async () => {
    const { buscar } = falso(() => new Response(new Blob(['png']), { status: 200, headers: { 'Content-Type': 'image/png' } }))
    const r = await criarPorta({ buscar }).pedir('paginaDoDocumento', { parametros: { documentId: DOCUMENTO, n: 1 } })
    expect(r.corpo).toBeInstanceOf(Blob)
  })

  it('descarta campo que o contrato não conhece e avisa quem pediu para saber', async () => {
    const aoDesconhecer = vi.fn()
    const { buscar } = falso(() =>
      json(200, {
        items: [{ childId: CRIANCA, nome: 'Benício', perfil: 'responsavel', nivel: null, vinculo: 'aprovado', novo: 1 }],
        nextCursor: null,
      }),
    )
    const r = await criarPorta({ buscar, aoDesconhecer }).pedir('minhasCriancas')
    expect(r.corpo.items[0]).not.toHaveProperty('novo')
    expect(aoDesconhecer).toHaveBeenCalledWith('minhasCriancas', ['items[0].novo'])
  })

  it('acusa quebra de contrato quando a forma não bate', async () => {
    const { buscar } = falso(() => json(200, { items: [{ childId: 'não é uuid', nome: 'x' }], nextCursor: null }))
    const erro = await falha(criarPorta({ buscar }).pedir('minhasCriancas'))
    expect(erro.tipo).toBe('contrato')
    expect(erro.message).toContain('items.0.childId')
  })

  it('acusa quebra de contrato em status de sucesso não previsto', async () => {
    const { buscar } = falso(() => json(200, {}))
    const erro = await falha(criarPorta({ buscar }).pedir('sair'))
    expect(erro.tipo).toBe('contrato')
    expect(erro.status).toBe(200)
  })
})

describe('resposta de erro', () => {
  it('lê o código do back no campo type', async () => {
    const { buscar } = falso(() => problema(409, 'decisoes_pendentes'))
    const erro = await falha(
      criarPorta({ buscar }).pedir('confirmarPagina', { parametros: { documentId: DOCUMENTO, n: 1 }, corpo: {} }),
    )
    expect(erro).toMatchObject({ tipo: 'recusado', status: 409, codigo: 'decisoes_pendentes', rota: 'confirmarPagina' })
  })

  it('trata 401 do framework, que vem sem código do back', async () => {
    const { buscar } = falso(() =>
      json(401, { type: 'https://tools.ietf.org/html/rfc9110#section-15.5.2', title: 'Unauthorized', status: 401 }),
    )
    const erro = await falha(criarPorta({ buscar }).pedir('minhasCriancas'))
    expect(erro).toMatchObject({ tipo: 'sem_sessao', status: 401, codigo: null })
  })

  it('trata 404 como não encontrado, com ou sem código', async () => {
    const comCodigo = falso(() => problema(404, 'nao_encontrado'))
    const semCodigo = falso(() => new Response('Not Found', { status: 404 }))
    const a = await falha(criarPorta({ buscar: comCodigo.buscar }).pedir('exames', { parametros: { childId: CRIANCA } }))
    const b = await falha(criarPorta({ buscar: semCodigo.buscar }).pedir('exames', { parametros: { childId: CRIANCA } }))
    expect(a.tipo).toBe('nao_encontrado')
    expect(b).toMatchObject({ tipo: 'nao_encontrado', codigo: null })
  })

  it('separa limite de pedidos, leitor fora e erro do servidor', async () => {
    const porta = (resposta: Response) => criarPorta({ buscar: falso(() => resposta).buscar })
    const pedido = { parametros: { childId: CRIANCA }, corpo: new Blob(['x']) }
    expect((await falha(porta(new Response(null, { status: 429 })).pedir('pedirLink', { corpo: {} }))).tipo).toBe('limite')
    expect((await falha(porta(problema(503, 'motor_ocupado')).pedir('enviarDocumento', pedido))).tipo).toBe('leitor')
    expect((await falha(porta(problema(502, 'motor_falhou')).pedir('enviarDocumento', pedido))).codigo).toBe('motor_falhou')
    expect((await falha(porta(new Response('<html>', { status: 500 })).pedir('enviarDocumento', pedido))).tipo).toBe('servidor')
  })

  it('ignora código que não é do contrato', async () => {
    const { buscar } = falso(() => problema(400, 'codigo_que_nao_existe'))
    const erro = await falha(criarPorta({ buscar }).pedir('pedirLink', { corpo: {} }))
    expect(erro).toMatchObject({ tipo: 'recusado', codigo: null })
  })

  it('separa falha de rede de pedido cancelado pela tela', async () => {
    const semRede: typeof fetch = async () => {
      throw new TypeError('Failed to fetch')
    }
    expect((await falha(criarPorta({ buscar: semRede }).pedir('minhasCriancas'))).tipo).toBe('rede')

    const controle = new AbortController()
    controle.abort()
    const cancelado: typeof fetch = async () => {
      throw new DOMException('Aborted', 'AbortError')
    }
    const erro = await falha(criarPorta({ buscar: cancelado }).pedir('minhasCriancas', { sinal: controle.signal }))
    expect(erro.tipo).toBe('cancelado')
  })
})
