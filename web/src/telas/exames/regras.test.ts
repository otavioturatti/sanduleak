import { describe, expect, it } from 'vitest'
import { limparAoSair } from '../../api/aoSair.ts'
import type { PontoDaSerie, QuemConferiu, QuemEnviou, Registro } from '../../api/modelos.ts'
import { aindaNaoConfirmado, apagarDestaque, laudoDoPonto, marcarEntrada, primeiraEntrada } from './regras.ts'
import { AVISO_DO_LAUDO, GRAFICO, notaDoEnvio, quemEnviouFrase } from './textos.ts'

const aFamilia: QuemEnviou = { id: 'u1', nome: null, ehVoce: false, verificado: false, grupo: 'familia' }
const iolanda: QuemConferiu = { id: 'u2', nome: 'Dra. Iolanda Ferraz Quintal', grupo: 'saude', ehVoce: false, verificado: true, em: '2023-10-20T12:00:00Z' }
const daFamiliaQueConferiu: QuemConferiu = { id: 'u1', nome: null, grupo: 'familia', ehVoce: false, verificado: false, em: '2023-10-19T12:00:00Z' }

function ponto(parcial: Partial<PontoDaSerie>): PontoDaSerie {
  return {
    dataColeta: '2023-10-17',
    valor: 5,
    laboratorio: 'Laboratório Quelvara',
    referencia: '4,0 a 5,6 %',
    documentId: 'd2',
    enviadoPor: aFamilia,
    origem: 'familia',
    conferidoPor: [daFamiliaQueConferiu],
    semConferenciaDoMedico: true,
    podeVerLaudo: true,
    podeBaixar: false,
    ...parcial,
  }
}

describe('"Ver o laudo" de um ponto', () => {
  it('quem não pode abrir a página não ganha o link: a tela diz que não abre, sem afirmar regra de acesso', () => {
    expect(laudoDoPonto(ponto({ podeVerLaudo: false }), 'c1', true)).toBeNull()
    expect(GRAFICO.laudoNaoAbre).toBe('A página deste laudo não abre para a sua conta.')
    expect(GRAFICO.laudoNaoAbreNaTabela).toBe('Não abre para a sua conta')
    // Nada do laudo (valor, exame, laboratório, data) nem de quem abre ou de pedir liberação.
    for (const frase of [GRAFICO.laudoNaoAbre, GRAFICO.laudoNaoAbreNaTabela]) {
      expect(frase).not.toMatch(/\d|valor|exame|%|Quelvara|família|quem enviou|liberar/i)
    }
  })

  it('a médica nível tudo abre na tela de conferir o laudo da família que nenhum médico conferiu', () => {
    expect(laudoDoPonto(ponto({}), 'c1', true)).toBe('/c/c1/laudo/d2')
    expect(laudoDoPonto(ponto({}), 'c1', false)).toBe('/c/c1/registro/d2')
  })

  it('laudo já conferido por um médico, ou sem o back dizer quem conferiu, abre o registro', () => {
    expect(laudoDoPonto(ponto({ semConferenciaDoMedico: false, conferidoPor: [daFamiliaQueConferiu, iolanda] }), 'c1', true)).toBe(
      '/c/c1/registro/d2',
    )
    expect(laudoDoPonto(ponto({ semConferenciaDoMedico: null, conferidoPor: [] }), 'c1', true)).toBe('/c/c1/registro/d2')
  })
})

describe('quem conferiu o laudo da família, no gráfico', () => {
  it('o back diz que nenhum médico conferiu', () => {
    expect(notaDoEnvio(ponto({}))).toBe('ainda sem conferência do médico')
    expect(quemEnviouFrase(ponto({}), true)).toBe('Enviado pela família, ainda sem conferência do médico. No laudo, você confere também.')
  })

  it('o back diz que um médico conferiu, e quem', () => {
    const conferido = ponto({ semConferenciaDoMedico: false, conferidoPor: [daFamiliaQueConferiu, iolanda] })
    expect(notaDoEnvio(conferido)).toBe('conferido também por Dra. Iolanda Ferraz Quintal')
    expect(quemEnviouFrase(conferido, true)).toBe('Enviado pela família, conferido também por Dra. Iolanda Ferraz Quintal.')
  })

  it('o back não diz quem conferiu: nada sobre o médico, e a médica não é mandada conferir também', () => {
    const semDizer = ponto({ semConferenciaDoMedico: null, conferidoPor: [] })
    expect(notaDoEnvio(semDizer)).toBeNull()
    expect(quemEnviouFrase(semDizer, true)).toBe('Enviado pela família.')
  })

  it('"falso" sem ninguém da saúde na lista também não inventa quem conferiu', () => {
    expect(notaDoEnvio(ponto({ semConferenciaDoMedico: false, conferidoPor: [daFamiliaQueConferiu] }))).toBeNull()
  })

  it('o laudo de um profissional não leva nota', () => {
    expect(notaDoEnvio(ponto({ origem: 'profissional', enviadoPor: { ...aFamilia, grupo: 'saude', nome: 'Taíssa' } }))).toBeNull()
  })
})

describe('as datas dos laudos de uma referência impressa', () => {
  it('uma data, várias datas, e a data repetida sai uma vez só, com a contagem', () => {
    expect(GRAFICO.laudosDe(['19/03/2024'])).toBe('Laudo de 19/03/2024')
    expect(GRAFICO.laudosDe(['11/04/2023', '17/10/2023', '12/08/2024'])).toBe('Laudos de 11/04/2023, 17/10/2023 e 12/08/2024')
    expect(GRAFICO.laudosDe(['19/03/2024', '19/03/2024'])).toBe('2 laudos de 19/03/2024')
    expect(GRAFICO.laudosDe(['19/03/2024', '19/03/2024', '12/08/2024'])).toBe('3 laudos, de 19/03/2024 e 12/08/2024')
  })
})

describe('o ponto em destaque', () => {
  it('cada origem só apaga o que ela acendeu', () => {
    const peloTeclado = { indice: 1, origem: 'teclado' as const }
    expect(apagarDestaque(peloTeclado, 1, 'mouse')).toBe(peloTeclado)
    expect(apagarDestaque(peloTeclado, 2, 'teclado')).toBe(peloTeclado)
    expect(apagarDestaque(peloTeclado, 1, 'teclado')).toBeNull()
    expect(apagarDestaque({ indice: 0, origem: 'tabela' }, 0, 'tabela')).toBeNull()
    expect(apagarDestaque(null, 0, 'mouse')).toBeNull()
  })
})

describe('a linha do gráfico se desenha só na primeira vez', () => {
  it('por criança, nesta visita', () => {
    expect(primeiraEntrada('crianca-a')).toBe(true)
    marcarEntrada('crianca-a')
    expect(primeiraEntrada('crianca-a')).toBe(false)
    expect(primeiraEntrada('crianca-b')).toBe(true)
  })

  it('a conta que sai leva junto: a próxima conta na mesma aba vê a linha se desenhar de novo', () => {
    marcarEntrada('crianca-c')
    limparAoSair()
    expect(primeiraEntrada('crianca-c')).toBe(true)
  })
})

describe('o aviso de laudo ainda não confirmado, em Exames', () => {
  function registro(parcial: Partial<Registro>): Registro {
    return {
      documentId: 'd9',
      tipo: 'laudo',
      titulo: 'Laudo de exames, Laboratório Quelvara',
      situacao: 'aguardando',
      dataDoDocumento: null,
      enviadoEm: '2026-11-27T15:00:00Z',
      dataNoFio: '2026-11-27',
      laboratorio: 'Laboratório Quelvara',
      enviadoPor: { id: null, nome: null, ehVoce: false, verificado: false, grupo: null },
      origem: null,
      selos: [],
      valoresAConferir: null,
      podeConferir: true,
      podeConferirTambem: false,
      esperaPorVoce: false,
      podeEsperarPorVoce: false,
      podeAbrir: true,
      podeBaixar: false,
      miniatura: null,
      recusa: null,
      conferidoPor: [],
      semConferenciaDoMedico: null,
      ...parcial,
    }
  }

  it('aparece com o laudo que espera quem olha e com o que talvez espere (o back não diz se a leitura terminou)', () => {
    expect(aindaNaoConfirmado(registro({ esperaPorVoce: true }))).toBe(true)
    expect(aindaNaoConfirmado(registro({ podeEsperarPorVoce: true }))).toBe(true)
    expect(aindaNaoConfirmado(registro({}))).toBe(false)
    expect(aindaNaoConfirmado(registro({ situacao: 'conferido', podeConferirTambem: true, esperaPorVoce: true }))).toBe(false)
    expect(aindaNaoConfirmado(registro({ situacao: 'recusado', podeEsperarPorVoce: true }))).toBe(false)
  })

  it('só diz "por você" quando o back diz de quem é; e não diz que outro laudo espera quem olha', () => {
    expect(AVISO_DO_LAUDO.depois('hoje', true)).toBe(', enviado hoje por você. Os valores dele aparecem aqui quando você confirmar o laudo.')
    expect(AVISO_DO_LAUDO.depois('hoje', false)).toBe(', enviado hoje. Os valores dele aparecem aqui quando o laudo for confirmado.')
    expect(AVISO_DO_LAUDO.outros(2)).toBe(' Mais 2 laudos ainda não confirmados na linha do tempo.')
  })
})
