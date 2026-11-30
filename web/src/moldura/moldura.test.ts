import { QueryClient } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'
import { aoSair, limparAoSair } from '../api/aoSair.ts'
import { ErroDaApi } from '../api/erros.ts'
import type { CriancaDaLista, OQuePosso, Pessoa, PessoasDaCrianca } from '../api/modelos.ts'
import { TITULO_DA_ABA } from '../textos/sessao.ts'
import { identidadeDaSessao, mesmaConta } from './contaDoCookie.ts'
import { chaveDaTela, entradaDaTela, marcarTelaAberta, proximaVisita } from './entradaDaTela.ts'
import {
  avisarTextoPerdido,
  encerrarNaAba,
  esquecerFimDaSessao,
  haSaidaPendente,
  marcarSaidaPendente,
  verFimDaSessao,
} from './fimDaSessao.ts'
import { ehFalhaAmbigua } from './pedidos.ts'
import { casaDaCrianca, decidirRota, desvioDaRota, ehContaDeEscola, ehContaDeFamilia, type PedidoDaRota } from './permissoes.ts'
import { nomeCurto, quemCuida } from './quemCuida.ts'
import type { AlcaDaRota } from './rotas.ts'
import { tituloComNome, tituloDaAba } from './tituloDaAba.ts'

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
    pode: { ...nada, verLinhaDoTempo: true, verExames: true, enviarDocumento: true },
    ...parcial,
  }
}

describe('casaDaCrianca e desvioDaRota', () => {
  it('saúde fica na linha do tempo e em Exames', () => {
    const c = crianca({})
    expect(casaDaCrianca(c)).toBe('/c/c1')
    expect(desvioDaRota(c, 'verExames')).toBeNull()
    expect(desvioDaRota(c, undefined)).toBeNull()
  })
  it('nível essencial não vê Exames: volta para a linha do tempo', () => {
    const c = crianca({ perfil: 'profissional_essencial', nivel: 'essencial', pode: { ...nada, verLinhaDoTempo: true } })
    expect(desvioDaRota(c, 'verExames')).toBe('/c/c1')
  })
  it('a casa da escola é a tela da escola; endereço de tela de saúde dá "não encontramos"', () => {
    const c = crianca({ perfil: 'escola', meuGrupo: 'escola', pode: { ...nada, verEscola: true, escreverObservacao: true } })
    expect(casaDaCrianca(c)).toBe('/c/c1/escola')
    expect(desvioDaRota(c, 'verLinhaDoTempo')).toBe('nao_encontrado')
    expect(desvioDaRota(c, 'verExames')).toBe('nao_encontrado')
    expect(desvioDaRota(c, 'enviarDocumento')).toBe('nao_encontrado')
    expect(desvioDaRota(c, 'verEscola')).toBeNull()
    expect(desvioDaRota(c, 'escreverObservacao')).toBeNull()
  })
  it('vínculo esperando o time leva ao aguardando, qualquer que seja a rota', () => {
    const c = crianca({ perfil: null, vinculo: 'pendente', meuGrupo: null, pode: nada })
    expect(casaDaCrianca(c)).toBe('/aguardando/c1')
    expect(desvioDaRota(c, 'verLinhaDoTempo')).toBe('/aguardando/c1')
  })
  it('acesso encerrado volta para a lista, sem dizer por quê', () => {
    const c = crianca({ perfil: 'revogado', pode: nada })
    expect(casaDaCrianca(c)).toBeNull()
    expect(desvioDaRota(c, undefined)).toBe('/criancas')
  })
})

function pessoa(parcial: Partial<Pessoa>): Pessoa {
  return {
    id: 'p',
    nome: null,
    grupo: 'saude',
    papel: 'profissional',
    nivel: null,
    conselho: null,
    verificado: false,
    ativo: true,
    ehVoce: false,
    ...parcial,
  }
}

describe('quemCuida', () => {
  it('diz quem cuida em cada grupo, com você primeiro', () => {
    const pessoas: PessoasDaCrianca = {
      conhecidas: true,
      estrelas: { familia: 'presente', saude: 'acesa', escola: 'presente' },
      pessoas: [
        pessoa({ id: 'a', grupo: 'familia', papel: 'responsavel' }),
        pessoa({ id: 'b', nome: 'Taíssa Moreira Valente' }),
        pessoa({ id: 'c', nome: 'Dra. Iolanda Ferraz Quintal', ehVoce: true }),
        pessoa({ id: 'd', grupo: 'escola', papel: 'escola', nome: 'Escola Girassol' }),
      ],
    }
    // A responsável sem nome para quem olha não vira "Responsável": o grupo fica só com o nome dele.
    expect(quemCuida(pessoas)).toEqual({ saude: 'Você e Taíssa', escola: 'Escola Girassol' })
  })
  it('quem não tem nome não vira "Alguém"', () => {
    const pessoas: PessoasDaCrianca = {
      conhecidas: true,
      estrelas: { familia: 'presente', saude: 'acesa', escola: 'presente' },
      pessoas: [pessoa({ id: 'b' }), pessoa({ id: 'c', ehVoce: true }), pessoa({ id: 'd', grupo: 'escola', papel: 'escola' })],
    }
    expect(quemCuida(pessoas)).toEqual({ saude: 'Você' })
  })
  it('a escola e o nível essencial veem só "Você" na estrela acesa', () => {
    const pessoas: PessoasDaCrianca = {
      conhecidas: true,
      estrelas: { familia: 'presente', saude: 'presente', escola: 'acesa' },
      pessoas: [pessoa({ id: 'b', nome: 'Taíssa Moreira Valente' }), pessoa({ id: 'd', grupo: 'escola', papel: 'escola', nome: 'Escola Girassol', ehVoce: true })],
    }
    expect(quemCuida(pessoas, false)).toEqual({ escola: 'Você' })
  })
  it('sem ninguém no grupo, a estrela apagada diz "Ninguém ainda"', () => {
    const pessoas: PessoasDaCrianca = { conhecidas: false, estrelas: { familia: 'apagada', saude: 'acesa', escola: 'apagada' }, pessoas: [] }
    expect(quemCuida(pessoas)).toEqual({ familia: 'Ninguém ainda', saude: 'Você', escola: 'Ninguém ainda' })
  })
  it('quem perdeu o acesso não aparece', () => {
    const pessoas: PessoasDaCrianca = {
      conhecidas: true,
      estrelas: { familia: 'apagada', saude: 'presente', escola: 'apagada' },
      pessoas: [pessoa({ nome: 'Taíssa Moreira Valente', ativo: false }), pessoa({ id: 'x', nome: 'Abel Moncorvo Tiscate' })],
    }
    expect(quemCuida(pessoas).saude).toBe('Abel')
  })
  it('nome curto guarda o tratamento', () => {
    expect(nomeCurto('Dra. Iolanda Ferraz Quintal')).toBe('Dra. Iolanda')
    expect(nomeCurto('Taíssa Moreira Valente')).toBe('Taíssa')
  })
})

// ---------------------------------------------------------------------------------------------
// A guarda: decide antes de desenhar, nunca em laço, e a escola nunca fica sabendo das telas de saúde
// ---------------------------------------------------------------------------------------------

const escola = crianca({ perfil: 'escola', meuGrupo: 'escola', nivel: null, pode: { ...nada, verEscola: true, escreverObservacao: true } })
const familia = crianca({
  perfil: 'responsavel',
  meuGrupo: 'familia',
  nivel: null,
  vinculo: 'aprovado',
  pode: { ...nada, verLinhaDoTempo: true, verExames: true, enviarDocumento: true, editarSobre: true, verEscola: true, baixarLinhaDoTempo: true },
})

/** As alças das rotas da casa da criança, como em src/rotas.tsx. */
const ALCAS: Record<string, AlcaDaRota> = {
  '/c/c1': { exige: 'verLinhaDoTempo' },
  '/c/c1/registro/d1': { exige: 'verLinhaDoTempo' },
  '/c/c1/sobre': { exige: 'editarSobre' },
  '/c/c1/enviar': { exige: 'enviarDocumento' },
  '/c/c1/laudo/d1': { exige: 'verLinhaDoTempo' },
  '/c/c1/exames': { exige: 'verExames' },
  '/c/c1/exames/hemoglobina_glicada': { exige: 'verExames' },
  '/c/c1/escola': { exige: 'verEscola', soEscola: true },
  '/c/c1/escola/observacao': { exige: 'escreverObservacao', soEscola: true },
}

function pedido(caminho: string, c: CriancaDaLista | null, parcial: Partial<PedidoDaRota> = {}): PedidoDaRota {
  return { caminho, alca: ALCAS[caminho] ?? {}, contaDeFamilia: false, childId: 'c1', crianca: c, ...parcial }
}

describe('a guarda das rotas', () => {
  it('a escola que digita o endereço de qualquer tela de saúde lê "não encontramos", como num endereço que não existe', () => {
    for (const caminho of ['/c/c1', '/c/c1/registro/d1', '/c/c1/sobre', '/c/c1/enviar', '/c/c1/laudo/d1', '/c/c1/exames', '/c/c1/exames/hemoglobina_glicada']) {
      expect(decidirRota(pedido(caminho, escola)), caminho).toEqual({ tipo: 'nao_encontrado' })
    }
    // A mesma resposta de uma criança que não está na lista.
    expect(decidirRota(pedido('/c/c1/exames', null))).toEqual({ tipo: 'nao_encontrado' })
    expect(decidirRota(pedido('/c/c1/escola', escola))).toEqual({ tipo: 'ficar' })
    expect(decidirRota(pedido('/c/c1/escola/observacao', escola))).toEqual({ tipo: 'ficar' })
  })

  it('a família que abre a tela da escola vai para a linha do tempo antes de a tela desenhar (e de ler a rota da escola)', () => {
    expect(decidirRota(pedido('/c/c1/escola', familia, { contaDeFamilia: true }))).toEqual({ tipo: 'ir', para: '/c/c1' })
    expect(decidirRota(pedido('/c/c1/escola/observacao', familia, { contaDeFamilia: true }))).toEqual({ tipo: 'ir', para: '/c/c1' })
  })

  it('nunca leva para o próprio endereço: a tela certa sendo a mesma que não pode ficar, é "não encontramos"', () => {
    const essencial = crianca({ perfil: 'profissional_essencial', nivel: 'essencial', pode: { ...nada, verLinhaDoTempo: true } })
    const comExigencia = pedido('/c/c1', essencial, { alca: { exige: 'verExames' } })
    expect(desvioDaRota(essencial, 'verExames')).toBe('/c/c1')
    expect(decidirRota(comExigencia)).toEqual({ tipo: 'nao_encontrado' })
    expect(decidirRota(pedido('/c/c1/', essencial, { alca: { exige: 'verExames' } }))).toEqual({ tipo: 'nao_encontrado' })
    expect(decidirRota(pedido('/c/c1/exames', essencial))).toEqual({ tipo: 'ir', para: '/c/c1' })
    expect(decidirRota(pedido('/criancas', null, { alca: { soResponsavel: true }, childId: undefined }))).toEqual({ tipo: 'nao_encontrado' })
  })

  it('criar e aguardar são só da família, também no back que não diz o tipo da conta', () => {
    const criar: AlcaDaRota = { soResponsavel: true }
    const naoFamilia = ehContaDeFamilia(null, [escola])
    expect(naoFamilia).toBe(false)
    expect(decidirRota({ caminho: '/criar', alca: criar, contaDeFamilia: naoFamilia, childId: undefined, crianca: null })).toEqual({ tipo: 'ir', para: '/criancas' })
    expect(ehContaDeFamilia(null, [familia])).toBe(true)
    expect(ehContaDeFamilia(null, [crianca({ perfil: null, vinculo: 'pendente', meuGrupo: null, pode: nada })])).toBe(true)
    expect(ehContaDeFamilia(null, [])).toBe(true)
    expect(ehContaDeFamilia('profissional', [familia])).toBe(false)
    expect(ehContaDeFamilia('responsavel', [])).toBe(true)
  })

  it('o vínculo esperando o time leva ao aguardando só a família; para outra conta, a criança não tem tela (sem laço com a lista)', () => {
    const esperando = crianca({ perfil: null, vinculo: null, meuGrupo: null, pode: nada })
    expect(casaDaCrianca(esperando, true)).toBe('/aguardando/c1')
    expect(casaDaCrianca(esperando, false)).toBeNull()
    expect(decidirRota(pedido('/c/c1', esperando))).toEqual({ tipo: 'ir', para: '/criancas' })
  })

  it('a casa da escola é só da conta de escola', () => {
    const visitante = crianca({ perfil: 'visitante', meuGrupo: null, pode: { ...nada, verEscola: true } })
    expect(casaDaCrianca(visitante)).toBeNull()
    expect(casaDaCrianca(escola)).toBe('/c/c1/escola')
  })

  it('sabe quando a conta é de escola, com e sem o tipo da conta', () => {
    expect(ehContaDeEscola({ tipoDeConta: 'escola' }, [])).toBe(true)
    expect(ehContaDeEscola({ tipoDeConta: 'instrutor' }, [])).toBe(true)
    expect(ehContaDeEscola({ tipoDeConta: 'profissional' }, [escola])).toBe(false)
    expect(ehContaDeEscola({ tipoDeConta: null }, [escola])).toBe(true)
    expect(ehContaDeEscola({ tipoDeConta: null }, [familia])).toBe(false)
  })
})

describe('o título da aba', () => {
  it('a família e a saúde nível tudo leem o nome da criança; a escola e o nível essencial, não', () => {
    expect(tituloComNome({ papel: 'responsavel', nivel: null })).toBe(true)
    expect(tituloComNome({ papel: 'profissional', nivel: 'tudo' })).toBe(true)
    expect(tituloComNome({ papel: 'profissional', nivel: 'essencial' })).toBe(false)
    expect(tituloComNome({ papel: 'escola', nivel: null })).toBe(false)
    expect(tituloComNome({ papel: 'visitante', nivel: 'tudo' })).toBe(false)
    expect(tituloComNome(null)).toBe(false)
  })

  it('"Benício: Linha do tempo | Sanduleak", sem enfeite; sem nome, só a tela', () => {
    expect(tituloDaAba(TITULO_DA_ABA.linhaDoTempo, 'Benício')).toBe('Benício: Linha do tempo | Sanduleak')
    expect(tituloDaAba(TITULO_DA_ABA.conferirLaudo, 'Benício')).toBe('Benício: Conferir laudo | Sanduleak')
    expect(tituloDaAba(TITULO_DA_ABA.escola, null)).toBe('Página da escola | Sanduleak')
    expect(tituloDaAba(undefined, 'Benício')).toBe('Sanduleak')
    for (const titulo of Object.values(TITULO_DA_ABA)) expect(tituloDaAba(titulo, 'Benício')).not.toMatch(/[\u00b7\u2012-\u2015]/)
  })

  it('o título da escola não tem palavra de saúde', () => {
    for (const titulo of [TITULO_DA_ABA.escola, TITULO_DA_ABA.novaObservacao, TITULO_DA_ABA.observacoes]) {
      expect(titulo).not.toMatch(/exame|laudo|valor|curva|gr[aá]fico/i)
    }
  })
})

describe('a entrada inteira só na primeira abertura de cada tela', () => {
  it('a primeira abertura desce o fio do começo; a volta à mesma tela continua a cena de antes', () => {
    const linha = chaveDaTela('c-entrada', 'rota-linha')
    const laudo = chaveDaTela('c-entrada', 'rota-laudo')
    expect(entradaDaTela(linha)).toBe('inteira')
    const primeira = proximaVisita(null, 'k1', entradaDaTela(linha), 0.9)
    expect(primeira).toEqual({ visita: 'k1', entrada: 'inteira', chaveDaCena: 'k1', atraso: 0.9 })
    marcarTelaAberta(linha)

    const outraTela = proximaVisita(primeira, 'k2', entradaDaTela(laudo), 0.3)
    expect(outraTela).toEqual({ visita: 'k2', entrada: 'inteira', chaveDaCena: 'k2', atraso: 0.3 })
    marcarTelaAberta(laudo)

    const volta = proximaVisita(outraTela, 'k3', entradaDaTela(linha), 0.9)
    expect(volta).toEqual({ visita: 'k3', entrada: 'direta', chaveDaCena: 'k2', atraso: 0.3 })
    // A mesma tela de outra criança é outra tela.
    expect(entradaDaTela(chaveDaTela('outra-crianca', 'rota-linha'))).toBe('inteira')
  })

  it('a conta que sai leva junto a lista das telas abertas', () => {
    const chave = chaveDaTela('c-saida', 'rota')
    marcarTelaAberta(chave)
    expect(entradaDaTela(chave)).toBe('direta')
    limparAoSair()
    expect(entradaDaTela(chave)).toBe('inteira')
  })
})

describe('o fim da sessão na aba', () => {
  it('apaga a memória das consultas e roda as limpezas das telas, e conta como terminou', () => {
    const consultas = new QueryClient()
    consultas.setQueryData(['criancas'], [{ id: 'c1', nome: 'Benício Pedrassi Ervedal' }])
    const limpar = vi.fn()
    const desfazer = aoSair(limpar)
    encerrarNaAba('sessao_caiu', consultas)
    desfazer()
    expect(limpar).toHaveBeenCalledTimes(1)
    expect(consultas.getQueryCache().getAll()).toHaveLength(0)
    expect(consultas.getQueryData(['criancas'])).toBeUndefined()
    expect(verFimDaSessao()).toEqual({ motivo: 'sessao_caiu', perdeuTexto: false })
    esquecerFimDaSessao()
    expect(verFimDaSessao()).toBeNull()
  })

  it('a tela de entrar avisa do texto perdido só quando ninguém perguntou antes', () => {
    expect(avisarTextoPerdido({ motivo: 'outra_aba', perdeuTexto: true })).toBe(true)
    expect(avisarTextoPerdido({ motivo: 'sessao_caiu', perdeuTexto: true })).toBe(true)
    expect(avisarTextoPerdido({ motivo: 'falta_de_uso', perdeuTexto: true })).toBe(false)
    expect(avisarTextoPerdido({ motivo: 'outra_aba', perdeuTexto: false })).toBe(false)
    expect(avisarTextoPerdido(null)).toBe(false)
  })

  it('a saída que o back não confirmou fica marcada até ser confirmada', () => {
    expect(haSaidaPendente()).toBe(false)
    marcarSaidaPendente(true)
    expect(haSaidaPendente()).toBe(true)
    marcarSaidaPendente(false)
    expect(haSaidaPendente()).toBe(false)
  })

  it('repetir às cegas só depois de uma recusa clara; sem resposta, a tela confere antes', () => {
    expect(ehFalhaAmbigua(new ErroDaApi('rede', 0, null, 'escreverObservacao'))).toBe(true)
    expect(ehFalhaAmbigua(new ErroDaApi('servidor', 500, null, 'escreverObservacao'))).toBe(true)
    expect(ehFalhaAmbigua(new ErroDaApi('leitor', 503, null, 'escreverObservacao'))).toBe(true)
    expect(ehFalhaAmbigua(new ErroDaApi('recusado', 400, 'dados_invalidos', 'escreverObservacao'))).toBe(false)
    expect(ehFalhaAmbigua(new ErroDaApi('sem_sessao', 401, null, 'escreverObservacao'))).toBe(false)
    expect(ehFalhaAmbigua(new ErroDaApi('limite', 429, null, 'criarHistorico'))).toBe(false)
  })
})

describe('a conta do cookie, quando alguém entra em outra aba', () => {
  const lista = [
    { id: 'c1', perfil: 'responsavel' as const, nivel: null, vinculo: 'aprovado' as const },
    { id: 'c2', perfil: 'responsavel' as const, nivel: null, vinculo: 'pendente' as const },
  ]

  it('com o id da conta, vale o id: a mesma conta que entrou de novo não muda nada', () => {
    const antes = identidadeDaSessao({ id: 'u-familia' }, lista)
    expect(mesmaConta(antes, { id: 'u-familia', criancas: '' })).toBe(true)
    expect(mesmaConta(antes, { id: 'u-medica', criancas: '' })).toBe(false)
    // Um lado sem id e o outro com: não dá para dizer que é a mesma.
    expect(mesmaConta(antes, { id: null, criancas: '' })).toBe(false)
  })

  it('sem "quem sou eu", vale a lista de crianças, em qualquer ordem', () => {
    const antes = identidadeDaSessao({ id: null }, lista)
    const mesmaLista = identidadeDaSessao({ id: null }, [...lista].reverse())
    expect(mesmaConta(antes, mesmaLista)).toBe(true)
    const outraConta = identidadeDaSessao({ id: null }, [{ id: 'c1', perfil: 'profissional_tudo', nivel: 'tudo', vinculo: null }])
    expect(mesmaConta(antes, outraConta)).toBe(false)
  })
})
