import { describe, expect, it } from 'vitest'
import { LIMITES, type StatusDoDocumento } from '../../../contrato/codigos.ts'
import type { Documento } from '../../../contrato/esquemas.ts'
import { ESPERA, andamentoDaLeitura, intervaloDeConsulta, proximoPasso } from './acompanhar.ts'
import {
  INICIO,
  avancar,
  consultaSozinha,
  falhaDoEnvio,
  podeTentarDeNovo,
  problemaDoArquivo,
  type Acontecimento,
  type ArquivoEscolhido,
  type Fase,
} from './maquina.ts'

const DOC = '0193a5b2-7c1e-7d3a-9f00-0000000000d1'
const OUTRO = '0193a5b2-7c1e-7d3a-9f00-0000000000d2'
const LAUDO: ArquivoEscolhido = { nome: 'crianca01_laudo01.pdf', tamanho: 180_000, tipo: 'application/pdf' }

function documento(status: StatusDoDocumento, mudancas: Partial<Documento> = {}): Documento {
  return {
    documentId: DOC,
    status,
    recusa: null,
    totalDePaginas: null,
    paginas: [],
    cabecalho: null,
    enviadoEm: '2026-11-26T22:00:00+00:00',
    ...mudancas,
  }
}

function seguir(inicio: Fase, ...acontecimentos: Acontecimento[]): Fase {
  return acontecimentos.reduce(avancar, inicio)
}

function acompanhando(agora = 0): Fase {
  return seguir(
    INICIO,
    { tipo: 'arquivo_escolhido', arquivo: LAUDO },
    { tipo: 'enviar' },
    { tipo: 'envio_aceito', documentId: DOC, agora },
  )
}

describe('escolher o arquivo', () => {
  it('aceita PDF dentro do limite', () => {
    expect(problemaDoArquivo(LAUDO)).toBeNull()
    expect(problemaDoArquivo({ ...LAUDO, tipo: '' })).toBeNull()
    expect(problemaDoArquivo({ ...LAUDO, tamanho: LIMITES.laudoBytes })).toBeNull()
  })

  it('recusa vazio, grande demais e o que não é PDF', () => {
    expect(problemaDoArquivo({ ...LAUDO, tamanho: 0 })).toBe('vazio')
    expect(problemaDoArquivo({ ...LAUDO, tamanho: LIMITES.laudoBytes + 1 })).toBe('grande_demais')
    expect(problemaDoArquivo({ nome: 'foto.jpg', tamanho: 10, tipo: 'image/jpeg' })).toBe('tipo_nao_aceito')
    expect(problemaDoArquivo({ nome: 'sem-extensao', tamanho: 10, tipo: '' })).toBe('tipo_nao_aceito')
  })

  it('fica em "escolher" com o problema, e segue para "pronto" quando serve', () => {
    const ruim = avancar(INICIO, { tipo: 'arquivo_escolhido', arquivo: { ...LAUDO, tamanho: 0 } })
    expect(ruim).toEqual({ fase: 'escolher', problema: 'vazio' })
    expect(avancar(ruim, { tipo: 'arquivo_escolhido', arquivo: LAUDO })).toEqual({ fase: 'pronto', arquivo: LAUDO })
  })

  it('remover o arquivo volta ao começo', () => {
    expect(seguir(INICIO, { tipo: 'arquivo_escolhido', arquivo: LAUDO }, { tipo: 'arquivo_removido' })).toEqual(INICIO)
  })
})

describe('enviar', () => {
  it('só envia com arquivo pronto', () => {
    expect(avancar(INICIO, { tipo: 'enviar' })).toEqual(INICIO)
    expect(seguir(INICIO, { tipo: 'arquivo_escolhido', arquivo: LAUDO }, { tipo: 'enviar' }).fase).toBe('enviando')
  })

  it('passa a acompanhar quando o back aceita', () => {
    expect(acompanhando(1_000)).toMatchObject({ fase: 'acompanhando', documentId: DOC, documento: null, desde: 1_000 })
  })

  it('guarda o motivo da falha e deixa tentar de novo quando faz sentido', () => {
    const enviando = seguir(INICIO, { tipo: 'arquivo_escolhido', arquivo: LAUDO }, { tipo: 'enviar' })
    const ocupado = avancar(enviando, { tipo: 'envio_falhou', falha: 'leitor_ocupado' })
    expect(ocupado).toEqual({ fase: 'envio_falhou', arquivo: LAUDO, falha: 'leitor_ocupado' })
    expect(avancar(ocupado, { tipo: 'enviar' }).fase).toBe('enviando')

    const grande = avancar(enviando, { tipo: 'envio_falhou', falha: 'grande_demais' })
    expect(avancar(grande, { tipo: 'enviar' })).toBe(grande)
  })

  it('não recomeça com o pedido no ar', () => {
    const enviando = seguir(INICIO, { tipo: 'arquivo_escolhido', arquivo: LAUDO }, { tipo: 'enviar' })
    expect(avancar(enviando, { tipo: 'novo_envio' })).toBe(enviando)
    expect(avancar(enviando, { tipo: 'arquivo_escolhido', arquivo: LAUDO })).toBe(enviando)
  })

  it('traduz o erro da porta para o motivo da tela', () => {
    expect(falhaDoEnvio('recusado', 'grande_demais')).toBe('grande_demais')
    expect(falhaDoEnvio('leitor', 'motor_ocupado')).toBe('leitor_ocupado')
    expect(falhaDoEnvio('leitor', 'motor_indisponivel')).toBe('leitor_fora')
    expect(falhaDoEnvio('leitor', 'motor_falhou')).toBe('leitor_falhou')
    expect(falhaDoEnvio('leitor', null)).toBe('leitor_fora')
    expect(falhaDoEnvio('rede', null)).toBe('rede')
    expect(falhaDoEnvio('sem_sessao', null)).toBe('sem_sessao')
    expect(falhaDoEnvio('nao_encontrado', 'nao_encontrado')).toBe('nao_encontrado')
    expect(falhaDoEnvio('servidor', null)).toBe('outro')
    expect(podeTentarDeNovo('rede')).toBe(true)
    expect(podeTentarDeNovo('sem_sessao')).toBe(false)
  })
})

describe('acompanhar a leitura', () => {
  it('segue acompanhando enquanto a leitura anda e marca a novidade', () => {
    const lendo = documento('lendo', { totalDePaginas: 2, paginas: [{ numero: 1, estado: 'lendo', confirmada: false }] })
    const a = avancar(acompanhando(0), { tipo: 'documento_chegou', documento: documento('recebido'), agora: 2_000 })
    const b = avancar(a, { tipo: 'documento_chegou', documento: lendo, agora: 10_000 })
    const c = avancar(b, { tipo: 'documento_chegou', documento: lendo, agora: 14_000 })
    expect(a).toMatchObject({ fase: 'acompanhando', ultimaNovidade: 2_000 })
    expect(b).toMatchObject({ fase: 'acompanhando', ultimaNovidade: 10_000 })
    expect(c).toMatchObject({ fase: 'acompanhando', ultimaNovidade: 10_000 })
  })

  it('leva cada fim de leitura à fase certa', () => {
    const fim = (d: Documento) => avancar(acompanhando(), { tipo: 'documento_chegou', documento: d, agora: 5_000 })
    expect(fim(documento('aguardando_conferencia')).fase).toBe('conferir')
    expect(fim(documento('sem_leitura_automatica')).fase).toBe('sem_leitura')
    expect(fim(documento('recusado', { recusa: 'senha_de_abertura' }))).toEqual({
      fase: 'recusado',
      documentId: DOC,
      recusa: 'senha_de_abertura',
    })
    expect(fim(documento('conferido')).fase).toBe('conferido')
    expect(fim(documento('nao_confirmado'))).toEqual({ fase: 'encerrado', documentId: DOC, status: 'nao_confirmado' })
    expect(fim(documento('indisponivel_no_motor'))).toMatchObject({ fase: 'encerrado' })
  })

  it('passa de conferir para conferido quando a última página é confirmada', () => {
    const conferir = avancar(acompanhando(), { tipo: 'documento_chegou', documento: documento('aguardando_conferencia'), agora: 1 })
    expect(avancar(conferir, { tipo: 'documento_chegou', documento: documento('conferido'), agora: 2 }).fase).toBe('conferido')
  })

  it('ignora resposta de outro documento', () => {
    const fase = acompanhando()
    const alheio = documento('conferido', { documentId: OUTRO })
    expect(avancar(fase, { tipo: 'documento_chegou', documento: alheio, agora: 1 })).toBe(fase)
  })

  it('esgota a espera quando nada muda por tempo demais, e não antes', () => {
    const fase = avancar(acompanhando(0), { tipo: 'documento_chegou', documento: documento('lendo'), agora: 1_000 })
    expect(avancar(fase, { tipo: 'tempo', agora: 1_000 + ESPERA.semNovidadeMaxima - 1 }).fase).toBe('acompanhando')
    const esgotada = avancar(fase, { tipo: 'tempo', agora: 1_000 + ESPERA.semNovidadeMaxima })
    expect(esgotada).toMatchObject({ fase: 'espera_esgotada', documentId: DOC })
    expect(consultaSozinha(esgotada)).toBe(false)
  })

  it('depois da espera esgotada, volta sozinha só se algo mudou, ou quando a pessoa pede', () => {
    const lendo = documento('lendo')
    const esgotada = seguir(
      acompanhando(0),
      { tipo: 'documento_chegou', documento: lendo, agora: 1_000 },
      { tipo: 'tempo', agora: 1_000 + ESPERA.semNovidadeMaxima },
    )
    expect(avancar(esgotada, { tipo: 'documento_chegou', documento: lendo, agora: 900_000 }).fase).toBe('espera_esgotada')
    const andou = documento('lendo', { totalDePaginas: 1, paginas: [{ numero: 1, estado: 'lendo', confirmada: false }] })
    expect(avancar(esgotada, { tipo: 'documento_chegou', documento: andou, agora: 900_000 })).toMatchObject({
      fase: 'acompanhando',
      ultimaNovidade: 900_000,
    })
    expect(avancar(esgotada, { tipo: 'documento_chegou', documento: documento('aguardando_conferencia'), agora: 900_000 }).fase).toBe('conferir')
    expect(avancar(esgotada, { tipo: 'esperar_mais', agora: 950_000 })).toMatchObject({ fase: 'acompanhando', ultimaNovidade: 950_000 })
  })

  it('retoma um documento que já existe e recomeça do zero com novo envio', () => {
    const retomado = avancar(INICIO, { tipo: 'retomar', documentId: DOC, agora: 7 })
    expect(retomado).toMatchObject({ fase: 'acompanhando', documentId: DOC, documento: null })
    const conferido = avancar(retomado, { tipo: 'documento_chegou', documento: documento('conferido'), agora: 8 })
    expect(avancar(conferido, { tipo: 'novo_envio' })).toEqual(INICIO)
  })
})

describe('quando consultar de novo', () => {
  it('espaça as consultas com o tempo', () => {
    expect(intervaloDeConsulta(0)).toBe(2_000)
    expect(intervaloDeConsulta(29_999)).toBe(2_000)
    expect(intervaloDeConsulta(30_000)).toBe(4_000)
    expect(intervaloDeConsulta(120_000)).toBe(8_000)
  })

  it('para quando a leitura terminou, a aba sumiu ou a espera esgotou', () => {
    const base = { desdeOEnvioMs: 5_000, semNovidadeHaMs: 1_000, abaVisivel: true }
    expect(proximoPasso({ ...base, status: 'lendo' })).toEqual({ tipo: 'consultar', emMs: 2_000 })
    expect(proximoPasso({ ...base, status: 'aguardando_conferencia' })).toEqual({ tipo: 'parar', motivo: 'terminou' })
    expect(proximoPasso({ ...base, status: 'lendo', abaVisivel: false })).toEqual({ tipo: 'parar', motivo: 'aba_oculta' })
    expect(proximoPasso({ ...base, status: 'lendo', semNovidadeHaMs: ESPERA.semNovidadeMaxima })).toEqual({
      tipo: 'parar',
      motivo: 'espera_esgotada',
    })
  })

  it('conta páginas lidas sem inventar porcentagem', () => {
    const d = documento('lendo', {
      totalDePaginas: 3,
      paginas: [
        { numero: 1, estado: 'pronta', confirmada: false },
        { numero: 2, estado: 'falhou', confirmada: false },
        { numero: 3, estado: 'lendo', confirmada: false },
      ],
    })
    expect(andamentoDaLeitura(d)).toEqual({ lidas: 2, total: 3 })
    expect(andamentoDaLeitura(documento('recebido'))).toEqual({ lidas: 0, total: null })
  })
})
