import { describe, expect, it } from 'vitest'
import { cursorDepoisDaMascara, dataDigitadaParaIso, isoParaDataDigitada, mascararCodigo, mascararData } from './mascara.ts'

describe('mascararData', () => {
  it('põe as barras enquanto a pessoa digita', () => {
    expect(mascararData('1')).toBe('1')
    expect(mascararData('19')).toBe('19')
    expect(mascararData('190')).toBe('19/0')
    expect(mascararData('1903')).toBe('19/03')
    expect(mascararData('19032')).toBe('19/03/2')
    expect(mascararData('19032024')).toBe('19/03/2024')
  })
  it('aceita colar com barras, traço ou espaço e corta no oitavo dígito', () => {
    expect(mascararData('19/03/2024')).toBe('19/03/2024')
    expect(mascararData('19-03-2024 ')).toBe('19/03/2024')
    expect(mascararData('190320241')).toBe('19/03/2024')
  })
  it('apagar a barra apaga junto o que vinha antes dela', () => {
    expect(mascararData('19/')).toBe('19')
    expect(mascararData('19/03/')).toBe('19/03')
  })
})

describe('mascararCodigo', () => {
  it('fica só com os 6 números', () => {
    expect(mascararCodigo('482 931')).toBe('482931')
    expect(mascararCodigo('48-29-31-9')).toBe('482931')
    expect(mascararCodigo('abc')).toBe('')
  })
})

describe('cursorDepoisDaMascara', () => {
  it('fica depois do mesmo número de dígitos', () => {
    expect(cursorDepoisDaMascara('19/03/2024', 0)).toBe(0)
    expect(cursorDepoisDaMascara('19/03/2024', 2)).toBe(2)
    expect(cursorDepoisDaMascara('19/03/2024', 3)).toBe(4)
    expect(cursorDepoisDaMascara('19/03/2024', 8)).toBe(10)
    expect(cursorDepoisDaMascara('19/0', 9)).toBe(4)
  })
})

describe('dataDigitadaParaIso', () => {
  it('converte data válida', () => {
    expect(dataDigitadaParaIso('19/03/2024')).toBe('2024-03-19')
    expect(dataDigitadaParaIso('29/02/2024')).toBe('2024-02-29')
  })
  it('recusa data incompleta ou que não existe', () => {
    expect(dataDigitadaParaIso('19/03/24')).toBeNull()
    expect(dataDigitadaParaIso('31/02/2024')).toBeNull()
    expect(dataDigitadaParaIso('29/02/2023')).toBeNull()
    expect(dataDigitadaParaIso('00/01/2024')).toBeNull()
    expect(dataDigitadaParaIso('')).toBeNull()
  })
  it('faz o caminho de volta', () => {
    expect(isoParaDataDigitada('2024-03-19')).toBe('19/03/2024')
  })
})
