import { describe, expect, it } from 'vitest'
import { ERROS, RECUSAS as CODIGOS_DE_RECUSA, STATUS_DO_DOCUMENTO, type CodigoDeErro } from '../../contrato/codigos.ts'
import { ErroDaApi, type TipoDeErro } from '../api/erros.ts'
import { ERROS_POR_CODIGO, ERROS_POR_TIPO, PALAVRAS_QUE_A_ESCOLA_NAO_VE, textoDoErro } from './erros.ts'
import { RECUSAS, textoDaRecusa } from './recusas.ts'
import { SITUACAO_DO_DOCUMENTO } from './situacoes.ts'
import * as todos from './index.ts'

const PROIBIDAS = [/\bpronto\b/i, /garantid/i, /100\s?%/, /estrelinha/i, /fora da curva/i]

function textosDe(valor: unknown): string[] {
  if (typeof valor === 'string') return [valor]
  if (typeof valor === 'function') return []
  if (valor && typeof valor === 'object') return Object.values(valor).flatMap(textosDe)
  return []
}

describe('textos', () => {
  it('cobrem todo código de erro, recusa e situação do contrato', () => {
    for (const codigo of Object.keys(ERROS)) expect(ERROS_POR_CODIGO).toHaveProperty(codigo)
    for (const codigo of CODIGOS_DE_RECUSA) expect(RECUSAS).toHaveProperty(codigo)
    for (const codigo of STATUS_DO_DOCUMENTO) expect(SITUACAO_DO_DOCUMENTO).toHaveProperty(codigo)
  })

  it('nunca prometem o que o produto não garante', () => {
    for (const texto of textosDe(todos)) for (const proibida of PROIBIDAS) expect(texto).not.toMatch(proibida)
  })

  it('escolhem o texto pelo código, depois pelo tipo', () => {
    expect(textoDoErro(new ErroDaApi('recusado', 400, 'codigo_invalido', 'confirmar')).titulo).toBe(
      ERROS_POR_CODIGO.codigo_invalido.titulo,
    )
    expect(textoDoErro(new ErroDaApi('rede', 0, null, 'eu'))).toBe(ERROS_POR_TIPO.rede)
    expect(textoDoErro(new Error('qualquer'))).toBe(ERROS_POR_TIPO.servidor)
  })

  it('nenhum texto de falha da escola fala de exame, laudo, valor, curva, gráfico ou do leitor', () => {
    const tipos = Object.keys(ERROS_POR_TIPO) as TipoDeErro[]
    const erros = [
      ...tipos.map((tipo) => new ErroDaApi(tipo, 0, null, 'visaoDaEscola')),
      ...(Object.keys(ERROS) as CodigoDeErro[]).map((codigo) => new ErroDaApi('recusado', 409, codigo, 'escreverObservacao')),
      new Error('qualquer outra coisa'),
    ]
    for (const erro of erros) {
      const { titulo, oQueFazer } = textoDoErro(erro, 'escola')
      expect(`${titulo} ${oQueFazer}`).not.toMatch(PALAVRAS_QUE_A_ESCOLA_NAO_VE)
    }
    expect(textoDoErro(new ErroDaApi('leitor', 503, null, 'escreverObservacao'), 'escola')).toEqual(ERROS_POR_TIPO.servidor)
    expect(textoDoErro(new ErroDaApi('leitor', 502, 'motor_falhou', 'visaoDaEscola'), 'escola')).toEqual(ERROS_POR_TIPO.servidor)
    expect(textoDoErro(new ErroDaApi('rede', 0, null, 'escreverObservacao'), 'escola').titulo).toBe('A conexão caiu')
    expect(textoDoErro(new ErroDaApi('recusado', 400, 'dados_invalidos', 'escreverObservacao'), 'escola')).toBe(ERROS_POR_CODIGO.dados_invalidos)
  })

  it('recusa nova do leitor cai no texto geral, sem mostrar o código', () => {
    const texto = textoDaRecusa('motivo_que_ainda_nao_existe')
    expect(texto.problema).not.toContain('motivo_que_ainda_nao_existe')
    expect(textoDaRecusa('senha_de_abertura')).toBe(RECUSAS.senha_de_abertura)
  })
})
