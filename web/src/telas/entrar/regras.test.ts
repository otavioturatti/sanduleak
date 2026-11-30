import { describe, expect, it } from 'vitest'
import { ErroDaApi } from '../../api/erros.ts'
import {
  celularParaEnviar,
  codigoCompleto,
  erroDoCodigo,
  errosDoPedido,
  grupoDaConta,
  temErro,
  TENTATIVAS_DO_CODIGO,
  textoDaFalhaNaEntrada,
  tokenDoEndereco,
} from './regras.ts'

describe('o celular que vai para o back', () => {
  it('tira a máscara e deixa só os algarismos', () => {
    expect(celularParaEnviar('(00) 90000-0001')).toBe('00900000001')
    expect(celularParaEnviar(' 00 9 0000 0001 ')).toBe('00900000001')
  })
  it('guarda o "+" de quem escreveu com o código do país', () => {
    expect(celularParaEnviar('+55 (00) 90000-0001')).toBe('+5500900000001')
    expect(celularParaEnviar('+5500000000002')).toBe('+5500000000002')
  })
})

describe('o pedido do link', () => {
  it('pede os dois campos', () => {
    const erros = errosDoPedido('', '')
    expect(erros.email).toBe('Escreva o seu e-mail.')
    expect(erros.celular).toBe('Escreva o seu celular, com DDD.')
    expect(temErro(erros)).toBe(true)
  })
  it('confere o e-mail como o back', () => {
    expect(errosDoPedido('iolanda@quintal', '(00) 90000-0001').email).toMatch(/Confira o e-mail/)
    expect(errosDoPedido('iolanda quintal@exemplo.test', '(00) 90000-0001').email).toMatch(/Confira o e-mail/)
    expect(errosDoPedido(' Iolanda@Quintal.example ', '(00) 90000-0001')).toEqual({})
  })
  it('aceita de 10 a 15 algarismos no celular', () => {
    expect(errosDoPedido('a@b.c', '(00) 9000-000').celular).toMatch(/Falta número/)
    expect(errosDoPedido('a@b.c', '(00) 9000-0000')).toEqual({})
    expect(errosDoPedido('a@b.c', '+123456789012345')).toEqual({})
    expect(errosDoPedido('a@b.c', '+1234567890123456').celular).toMatch(/15 números/)
  })
})

describe('o token do link', () => {
  it('sai do fragmento do endereço', () => {
    expect(tokenDoEndereco('#t=AbC123_-xyz')).toBe('AbC123_-xyz')
    expect(tokenDoEndereco('t=AbC123_-xyz')).toBe('AbC123_-xyz')
  })
  it('é nulo quando o link chegou incompleto ou mexido', () => {
    expect(tokenDoEndereco('')).toBeNull()
    expect(tokenDoEndereco('#t=')).toBeNull()
    expect(tokenDoEndereco('#t=curto')).toBeNull()
    expect(tokenDoEndereco('#t=tem espaco aqui')).toBeNull()
  })
})

describe('o código do SMS', () => {
  it('tem 6 números', () => {
    expect(codigoCompleto('482913')).toBe(true)
    expect(codigoCompleto('48291')).toBe(false)
    expect(codigoCompleto('48291a')).toBe(false)
  })

  const errado = new ErroDaApi('recusado', 400, 'codigo_invalido', 'confirmarAparelho')
  const muitos = new ErroDaApi('limite', 429, null, 'confirmarAparelho')

  it('diz que falta número antes de mandar', () => {
    expect(erroDoCodigo(null, 0, true)?.titulo).toBe('Faltam números.')
    expect(erroDoCodigo(null, 0, false)).toBeNull()
  })
  it('diz que não confere enquanto há tentativa', () => {
    expect(erroDoCodigo(errado, 1, false)).toEqual({
      titulo: 'Este código não confere ou já venceu.',
      oQueFazer: 'Confira os 6 números no SMS e digite de novo.',
    })
  })
  it('depois das 5 tentativas, manda pedir outro link', () => {
    expect(erroDoCodigo(errado, TENTATIVAS_DO_CODIGO, false)?.titulo).toBe('Este código deixou de valer.')
  })
  it('o 429 diz da rede e do minuto, sem prometer prazo', () => {
    expect(erroDoCodigo(muitos, 0, false)?.titulo).toBe('Muitos pedidos desta rede em pouco tempo.')
    expect(textoDaFalhaNaEntrada(muitos, 'pedido').oQueFazer).toMatch(/^Espere 1 minuto e peça de novo/)
  })
})

describe('a estrela de quem sai', () => {
  it('sai do tipo da conta', () => {
    expect(grupoDaConta('responsavel')).toBe('familia')
    expect(grupoDaConta('profissional')).toBe('saude')
    expect(grupoDaConta('instrutor')).toBe('escola')
    expect(grupoDaConta(null)).toBeNull()
  })
})
