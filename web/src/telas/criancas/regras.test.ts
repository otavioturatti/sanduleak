import { describe, expect, it } from 'vitest'
import type { CriancaDaLista, OQuePosso } from '../../api/modelos.ts'
import {
  acharHistoricoCriado,
  cabemNaJanela,
  comecoDaConta,
  criancasComCasa,
  erroDoArquivo,
  erroDoNome,
  estadoDoVinculo,
  filtrarPeloNome,
  hojeIso,
  lerNascimento,
  oQueFalta,
  papelNaLista,
  tamanhoLegivel,
  textoDaPendencia,
} from './regras.ts'

const nada: OQuePosso = {
  verLinhaDoTempo: false,
  verExames: false,
  enviarDocumento: false,
  editarSobre: false,
  verEscola: false,
  escreverObservacao: false,
  lerAvisos: false,
  baixarLinhaDoTempo: false,
}

function crianca(parcial: Partial<CriancaDaLista>): CriancaDaLista {
  return {
    id: 'c1',
    nome: 'Benício Pedrassi Ervedal',
    perfil: 'profissional_tudo',
    nivel: 'tudo',
    vinculo: null,
    nascimento: null,
    laudosAConferir: null,
    meuGrupo: 'saude',
    pode: { ...nada, verLinhaDoTempo: true },
    ...parcial,
  }
}

describe('a lista de crianças', () => {
  it('diz o papel pelo perfil, nunca só pelo nível', () => {
    expect(papelNaLista(crianca({}))).toBe('Saúde, nível tudo')
    expect(papelNaLista(crianca({ perfil: 'profissional_essencial', nivel: 'essencial' }))).toBe('Saúde, nível essencial')
    expect(papelNaLista(crianca({ perfil: 'escola', nivel: null }))).toBe('Escola')
    expect(papelNaLista(crianca({ perfil: 'responsavel', vinculo: 'aprovado' }))).toBe('Responsável')
    expect(papelNaLista(crianca({ perfil: null, vinculo: 'pendente' }))).toBe('Aguardando o time')
    expect(papelNaLista(crianca({ perfil: null, vinculo: 'recusado' }))).toBe('Não aprovado')
  })

  it('diz a pendência no singular e no plural, e nada sem pendência', () => {
    expect(textoDaPendencia(1)).toBe('1 laudo espera você conferir')
    expect(textoDaPendencia(2)).toBe('2 laudos esperam você conferir')
    expect(textoDaPendencia(0)).toBeNull()
    expect(textoDaPendencia(null)).toBeNull()
  })

  it('tira da lista a criança sem tela nenhuma para esta conta (acesso encerrado)', () => {
    const lista = [crianca({ id: 'a' }), crianca({ id: 'b', perfil: 'revogado', pode: nada }), crianca({ id: 'c', perfil: null, vinculo: 'pendente', pode: nada })]
    expect(criancasComCasa(lista).map((c) => c.id)).toEqual(['a', 'c'])
    // O vínculo que espera o time só leva a alguma tela para a família: para outra conta, a lista não leva a uma tela
    // de onde a guarda mandaria de volta para a lista.
    expect(criancasComCasa(lista, false).map((c) => c.id)).toEqual(['a'])
  })

  it('filtra pelo nome sem ligar para acento nem maiúscula, palavra por palavra', () => {
    const lista = [{ nome: 'Benício Pedrassi Ervedal' }, { nome: 'Cândido Belmar Ostrelo' }, { nome: 'Odélia Brunsvik Taranel' }]
    expect(filtrarPeloNome(lista, 'benicio').map((c) => c.nome)).toEqual(['Benício Pedrassi Ervedal'])
    expect(filtrarPeloNome(lista, 'CANDIDO ostr').map((c) => c.nome)).toEqual(['Cândido Belmar Ostrelo'])
    expect(filtrarPeloNome(lista, '  ')).toHaveLength(3)
    expect(filtrarPeloNome(lista, 'zzz')).toEqual([])
  })

  it('mostra o começo certo para quem não tem criança', () => {
    expect(comecoDaConta('responsavel')).toBe('familia')
    expect(comecoDaConta(null)).toBe('familia')
    expect(comecoDaConta('profissional')).toBe('saude')
    expect(comecoDaConta('escola')).toBe('escola')
    expect(comecoDaConta('instrutor')).toBe('escola')
  })
})

describe('o vínculo da família', () => {
  it('só está aprovado com o perfil de responsável', () => {
    expect(estadoDoVinculo({ vinculo: 'aprovado', perfil: 'responsavel' })).toBe('aprovado')
    expect(estadoDoVinculo({ vinculo: 'pendente', perfil: null })).toBe('pendente')
    expect(estadoDoVinculo({ vinculo: 'recusado', perfil: null })).toBe('recusado')
    expect(estadoDoVinculo({ vinculo: null, perfil: null })).toBe('pendente')
  })
})

describe('criar o histórico', () => {
  it('pede o nome, até 200 letras', () => {
    expect(erroDoNome('  ')).toBe('Escreva o nome completo da criança.')
    expect(erroDoNome('Benício Pedrassi Ervedal')).toBeNull()
    expect(erroDoNome('a'.repeat(201))).toMatch(/200 letras/)
  })

  it('lê a data de nascimento: existe, não é futura e é de 1900 em diante', () => {
    const hoje = '2026-11-28'
    expect(lerNascimento('31/08/2017', hoje)).toEqual({ iso: '2017-08-31' })
    expect(lerNascimento('28/11/2026', hoje)).toEqual({ iso: '2026-11-28' })
    expect(lerNascimento('', hoje)).toEqual({ erro: 'Escreva a data de nascimento.' })
    expect(lerNascimento('31/02/2017', hoje)).toEqual({ erro: 'Confira a data: dia, mês e ano, como 31/08/2017.' })
    expect(lerNascimento('29/11/2026', hoje)).toEqual({ erro: 'A data de nascimento não pode ser depois de hoje.' })
    expect(lerNascimento('31/12/1899', hoje)).toEqual({ erro: 'Use uma data de 1900 em diante.' })
  })

  it('conta hoje no relógio de quem usa', () => {
    expect(hojeIso(new Date(2026, 10, 28, 23, 59))).toBe('2026-11-28')
    expect(hojeIso(new Date(2026, 0, 5))).toBe('2026-01-05')
  })

  it('aceita PDF, JPG e PNG de até 10 MB', () => {
    const mega = 1024 * 1024
    expect(erroDoArquivo({ name: 'certidao-ficticia.pdf', type: 'application/pdf', size: 1.2 * mega })).toBeNull()
    expect(erroDoArquivo({ name: 'documento.JPEG', type: '', size: 840 * 1024 })).toBeNull()
    expect(erroDoArquivo({ name: 'documento.heic', type: 'image/heic', size: 1000 })).toMatch(/não é PDF, JPG nem PNG/)
    expect(erroDoArquivo({ name: 'vazio.png', type: 'image/png', size: 0 })).toMatch(/vazio/)
    expect(erroDoArquivo({ name: 'grande.pdf', type: 'application/pdf', size: 10 * mega })).toBeNull()
    expect(erroDoArquivo({ name: 'grande.pdf', type: 'application/pdf', size: 10 * mega + 1 })).toMatch(/passa de 10 MB/)
  })

  it('mostra o tamanho como o computador mostra', () => {
    expect(tamanhoLegivel(840 * 1024)).toBe('840 KB')
    expect(tamanhoLegivel(1.2 * 1024 * 1024)).toBe('1,2 MB')
    expect(tamanhoLegivel(10 * 1024 * 1024)).toBe('10 MB')
    expect(tamanhoLegivel(100)).toBe('1 KB')
  })

  it('diz o que falta para enviar', () => {
    expect(oQueFalta({ nome: true, nascimento: true, documentos: 2 })).toBeNull()
    expect(oQueFalta({ nome: true, nascimento: true, documentos: 1 })).toBe('Falta 1 documento')
    expect(oQueFalta({ nome: true, nascimento: true, documentos: 0 })).toBe('Faltam 2 documentos')
    expect(oQueFalta({ nome: false, nascimento: true, documentos: 2 })).toBe('Falta o nome')
    expect(oQueFalta({ nome: true, nascimento: false, documentos: 2 })).toBe('Falta a data')
    expect(oQueFalta({ nome: false, nascimento: false, documentos: 0 })).toBe('Faltam 4 itens')
  })
})

describe('o histórico que pode ter sido criado num envio sem resposta', () => {
  const antes = new Set(['a'])
  it('acha a criança nova com o mesmo nome, sem ligar para acento, maiúscula nem espaço a mais', () => {
    const depois = [crianca({ id: 'a', nome: 'Aurora Belmonte Quintela' }), crianca({ id: 'n', nome: 'aurora  belmonte quintela ' })]
    expect(acharHistoricoCriado(antes, depois, 'Aurora Belmonte Quintela')).toBe('n')
  })
  it('não confunde com uma criança que já estava na lista nem com outro nome', () => {
    expect(acharHistoricoCriado(antes, [crianca({ id: 'a', nome: 'Aurora Belmonte Quintela' })], 'Aurora Belmonte Quintela')).toBeNull()
    expect(acharHistoricoCriado(antes, [crianca({ id: 'n', nome: 'Benício Pedrassi Ervedal' })], 'Aurora Belmonte Quintela')).toBeNull()
  })
})

describe('quantas crianças cabem na janela do computador', () => {
  it('a lista de 8 cabe em 900 px; a janela baixa prende o alto antes', () => {
    expect(cabemNaJanela(900)).toBe(8)
    expect(cabemNaJanela(1080)).toBeGreaterThan(8)
    expect(cabemNaJanela(730)).toBe(6)
    expect(cabemNaJanela(650)).toBe(6)
    expect(cabemNaJanela(620)).toBeGreaterThanOrEqual(5)
  })
})
