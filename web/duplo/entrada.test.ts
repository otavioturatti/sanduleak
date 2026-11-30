// Entrada e borda HTTP: link por e-mail, aparelho novo com código por SMS, sessão por cookie, sair,
// e os erros que o front trata pelo status (401, 403 de origem, 429 do limitador, 400 e 415 do framework).
import * as v from 'valibot'
import { describe, expect, it } from 'vitest'
import * as e from '../contrato/esquemas.ts'
import { CRIANCA, PESSOAS } from './cenarios.ts'
import {
  Cliente,
  caixa,
  codigoDoAviso,
  confirmarCodigoDoDia,
  entrar,
  novoDuplo,
  semTraceId,
  tokenDoLink,
  ultimoAvisoPara,
} from './teste-apoio.ts'

const PROBLEMA_401 = { type: 'https://tools.ietf.org/html/rfc9110#section-15.5.2', title: 'Unauthorized', status: 401 }

describe('entrada com aparelho novo', () => {
  it('pede link, recebe código por SMS, confirma e abre a sessão', () => {
    const { nucleo } = novoDuplo()
    const navegador = new Cliente(nucleo)
    const nova = { email: 'nova.familia@exemplo.test', celular: '+5500000000099' }

    expect(navegador.get('/me/children').status).toBe(401)
    const pedido = navegador.post('/auth/link', nova)
    expect(pedido.status).toBe(202)
    expect(pedido.bytes.length).toBe(0)

    // O link vai para a caixa de saída no formato do back.
    const [aviso] = caixa(nucleo)
    expect(aviso?.para).toBe(nova.email)
    expect(aviso?.arquivo).toMatch(/^\d{17}-[0-9a-f]{32}\.txt$/)
    expect(aviso?.texto).toMatch(/^Para entrar no Sanduleak, abra este link em até 15 minutos: http:\/\/localhost:5173\/entrar#t=/)
    const token = tokenDoLink(aviso?.texto ?? '')

    // Aparelho novo: 202 e o código vai por SMS para o celular.
    const confirmacao = navegador.post('/auth/link/confirm', { token, deviceId: 'aparelho-novo-1' })
    expect(confirmacao.status).toBe(202)
    expect(v.parse(e.PrecisaCodigo, confirmacao.json())).toEqual({ precisaCodigo: true, canal: 'sms' })
    expect(navegador.cookie).toBeNull()
    const sms = ultimoAvisoPara(nucleo, nova.celular)
    expect(sms).toMatch(/^Seu código do Sanduleak: \d{6}\. Vale por 10 minutos\.$/)
    const codigo = codigoDoAviso(sms)

    // Pedir de novo não gera outro código.
    expect(navegador.post('/auth/link/confirm', { token, deviceId: 'aparelho-novo-1' }).status).toBe(202)
    expect(caixa(nucleo).filter((a) => a.para === nova.celular)).toHaveLength(1)

    const errado = navegador.post('/auth/device/confirm', { token, deviceId: 'aparelho-novo-1', codigo: codigo === '000000' ? '111111' : '000000' })
    expect(errado.status).toBe(400)
    expect(errado.json().type).toBe('https://sanduleak.local/erros/codigo_invalido')

    const certo = navegador.post('/auth/device/confirm', { token, deviceId: 'aparelho-novo-1', codigo })
    expect(certo.status).toBe(204)
    const cookie = certo.cabecalhos['set-cookie']
    expect(cookie).toMatch(/^sdlk_sessao=[A-Za-z0-9_-]{43}; expires=.+ GMT; path=\/; samesite=strict; httponly$/)
    expect(cookie).not.toMatch(/domain=/i)

    // Conta nova nasce como responsável, sem criança.
    expect(navegador.get('/me/children').json()).toEqual({ items: [], nextCursor: null })
    expect(navegador.get('/me').json()).toMatchObject({ tipoDeConta: 'responsavel', nome: null, verificado: false })

    // O link já foi usado.
    const reuso = new Cliente(nucleo).post('/auth/link/confirm', { token, deviceId: 'outro-aparelho' })
    expect(reuso.status).toBe(400)
    expect(reuso.json().type).toBe('https://sanduleak.local/erros/link_invalido')

    // Aparelho agora é confiável: o próximo link entra direto (204).
    navegador.post('/auth/link', nova)
    const segundo = tokenDoLink(ultimoAvisoPara(nucleo, nova.email))
    const direto = new Cliente(nucleo).post('/auth/link/confirm', { token: segundo, deviceId: 'aparelho-novo-1' })
    expect(direto.status).toBe(204)

    // Sair derruba a sessão e apaga o cookie.
    const saida = navegador.post('/auth/logout')
    expect(saida.status).toBe(204)
    expect(saida.cabecalhos['set-cookie']).toBe('sdlk_sessao=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/; samesite=strict; httponly')
  })

  it('responde igual exista ou não a conta, e recusa e-mail ou celular fora do formato', () => {
    const { nucleo } = novoDuplo()
    const navegador = new Cliente(nucleo)
    const conhecida = navegador.post('/auth/link', { email: PESSOAS.familia.email, celular: PESSOAS.familia.celular })
    const desconhecida = navegador.post('/auth/link', { email: 'ninguem@exemplo.test', celular: '+5500000000098' })
    expect([conhecida.status, conhecida.texto]).toEqual([desconhecida.status, desconhecida.texto])
    const semCelular = navegador.post('/auth/link', { email: 'ninguem@exemplo.test' })
    expect(semCelular.status).toBe(400)
    expect(semCelular.cabecalhos['content-type']).toBe('application/problem+json')
    expect(semTraceId(semCelular)).toEqual({
      type: 'https://sanduleak.local/erros/dados_invalidos',
      title: 'E-mail ou celular fora do formato.',
      status: 400,
    })
  })

  it('erros do framework: 401 sem sessão, 400 sem corpo, 415 sem JSON, 404 e 405 de rota', () => {
    const { nucleo } = novoDuplo()
    const anonimo = new Cliente(nucleo)
    const semSessao = anonimo.get(`/children/${CRIANCA.childId}/timeline`)
    expect(semSessao.status).toBe(401)
    expect(semSessao.cabecalhos['content-type']).toBe('application/problem+json')
    expect(semTraceId(semSessao)).toEqual(PROBLEMA_401)
    expect(semSessao.json().traceId).toMatch(/^00-[0-9a-f]{32}-[0-9a-f]{16}-00$/)

    const familia = entrar(nucleo, 'familia')
    const vazio = familia.post('/auth/step-up')
    expect([vazio.status, semTraceId(vazio)['title']]).toEqual([400, 'Bad Request'])
    const texto = familia.post('/auth/step-up', new Uint8Array(Buffer.from('codigo=1')), {
      cabecalhos: { 'content-type': 'application/x-www-form-urlencoded' },
    })
    expect([texto.status, semTraceId(texto)['title']]).toEqual([415, 'Unsupported Media Type'])
    expect(familia.get('/rota-que-nao-existe').json().title).toBe('Not Found')
    const metodo = familia.pedir('DELETE', `/children/${CRIANCA.childId}/about`)
    expect(metodo.status).toBe(405)
    expect(metodo.cabecalhos['allow']).toBe('GET, POST')
    // Id que não é Guid não casa com a rota: 404 do framework, não do back.
    expect(familia.get('/documents/nao-e-guid').json().type).toBe('https://tools.ietf.org/html/rfc9110#section-15.5.5')
  })

  it('403 origem_invalida em POST sem Origin, antes de tudo', () => {
    const { nucleo } = novoDuplo()
    const resposta = new Cliente(nucleo).post('/auth/link', { email: 'a@exemplo.test', celular: '+5500000000097' }, { semOrigem: true })
    expect(resposta.status).toBe(403)
    expect(semTraceId(resposta)).toEqual({
      type: 'https://sanduleak.local/erros/origem_invalida',
      title: 'Origem do pedido não permitida.',
      status: 403,
    })
  })

  it('429 do limitador, somado entre as rotas de login, por endereço e por minuto', () => {
    const duplo = novoDuplo({ limiteLogin: 5 })
    const navegador = new Cliente(duplo.nucleo, '10.0.0.7')
    for (let i = 0; i < 3; i++) navegador.post('/auth/link', { email: `p${i}@exemplo.test`, celular: '+5500000000096' })
    navegador.post('/auth/link/confirm', { token: 'x', deviceId: 'y' })
    navegador.post('/auth/device/confirm', { token: 'x', deviceId: 'y', codigo: '000000' })
    const sexto = navegador.post('/auth/link', { email: 'p9@exemplo.test', celular: '+5500000000096' })
    expect(sexto.status).toBe(429)
    expect(semTraceId(sexto)).toEqual({ type: 'https://tools.ietf.org/html/rfc6585#section-4', title: 'Too Many Requests', status: 429 })
    // Outro endereço tem a própria janela; e a janela vira depois de um minuto.
    expect(new Cliente(duplo.nucleo, '10.0.0.8').post('/auth/link', { email: 'q@exemplo.test', celular: '+5500000000096' }).status).toBe(202)
    duplo.avancar(60_000)
    expect(navegador.post('/auth/link', { email: 'p9@exemplo.test', celular: '+5500000000096' }).status).toBe(202)
  })

  it('código do dia: download pede, SMS chega, confirma e baixa', () => {
    const { nucleo } = novoDuplo()
    const familia = entrar(nucleo, 'familia')
    const antes = familia.get(`/children/${CRIANCA.childId}/downloads/timeline.pdf`)
    expect(antes.status).toBe(403)
    expect(antes.json().type).toBe('https://sanduleak.local/erros/codigo_do_dia')

    expect(familia.post('/auth/step-up', { codigo: '12345' }).json().type).toBe('https://sanduleak.local/erros/codigo_invalido')
    confirmarCodigoDoDia(nucleo, familia, PESSOAS.familia.celular)
    expect(ultimoAvisoPara(nucleo, PESSOAS.familia.celular)).toMatch(/^Seu código do Sanduleak para baixar arquivos: \d{6}\./)

    const pdf = familia.get(`/children/${CRIANCA.childId}/downloads/timeline.pdf`)
    expect(pdf.status).toBe(200)
    expect(pdf.cabecalhos['content-type']).toBe('application/pdf')
    expect(pdf.cabecalhos['content-disposition']).toBe("attachment; filename=linha-do-tempo.pdf; filename*=UTF-8''linha-do-tempo.pdf")
    expect(Buffer.from(pdf.bytes).toString('latin1')).toMatch(/^%PDF-1\.4[\s\S]*%%EOF\n$/)
    expect(Buffer.from(pdf.bytes).toString('latin1')).toContain('por família')
  })
})
