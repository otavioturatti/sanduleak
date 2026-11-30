// Pessoas fixas e cenários de envio do duplo. Os testes de ponta a ponta importam daqui.
// Tudo fictício: nomes inventados, e-mails no domínio reservado exemplo.test, celulares +55000000000xx.
import type { Nivel, Perfil, Recusa, TipoDeConta } from '../contrato/codigos.ts'
import {
  DOCUMENTO_DO_LAUDO_01,
  DOCUMENTO_DO_LAUDO_02,
  ITENS_DO_LAUDO_01,
  ITENS_DO_LAUDO_01_PAGINA_2,
  ITENS_DO_LAUDO_02,
  numerar,
  type DocumentoDoLaudo,
  type ItemDoMotor,
  type PaginaDoLaudo,
} from './laudos.ts'

// ------------------------------------------------------------------------------------------------
// Pessoas
// ------------------------------------------------------------------------------------------------

export interface Pessoa {
  userId: string
  /** Nome da conta (display_name). Nulo para quem entrou pelo link, como a família. */
  nome: string | null
  email: string
  celular: string
  tipoDeConta: TipoDeConta
  /** Perfil na criança do estado "base". Nulo: sem acesso ativo. */
  perfil: Perfil | null
  /** Nível da concessão no estado "base" (nulo para responsável). */
  nivel: Nivel | null
  /** Aparelho já confiável nos dois estados: entrar com ele dá 204 direto, sem código por SMS. */
  aparelhoConfiavel: string
  /** Conselho do selo verificado, ou nulo sem selo. */
  conselho: string | null
}

export const PESSOAS = {
  familia: {
    userId: '01926a00-0000-7000-8000-000000000001',
    nome: null,
    email: 'familia@exemplo.test',
    celular: '+5500000000001',
    tipoDeConta: 'responsavel',
    perfil: 'responsavel',
    nivel: null,
    aparelhoConfiavel: 'aparelho-familia',
    conselho: null,
  },
  medica: {
    userId: '01926a00-0000-7000-8000-000000000002',
    nome: 'Dra. Iolanda Ferraz Quintal',
    email: 'medica@exemplo.test',
    celular: '+5500000000002',
    tipoDeConta: 'profissional',
    perfil: 'profissional_tudo',
    nivel: 'tudo',
    aparelhoConfiavel: 'aparelho-medica',
    conselho: 'CRM',
  },
  profissional: {
    userId: '01926a00-0000-7000-8000-000000000003',
    nome: 'Taíssa Moreira Valente',
    email: 'profissional@exemplo.test',
    celular: '+5500000000003',
    tipoDeConta: 'profissional',
    perfil: 'profissional_essencial',
    nivel: 'essencial',
    aparelhoConfiavel: 'aparelho-profissional',
    conselho: null,
  },
  escola: {
    userId: '01926a00-0000-7000-8000-000000000004',
    nome: 'Escola Girassol de Exemplo',
    email: 'escola@exemplo.test',
    celular: '+5500000000004',
    tipoDeConta: 'escola',
    perfil: 'escola',
    nivel: 'essencial',
    aparelhoConfiavel: 'aparelho-escola',
    conselho: null,
  },
  visitante: {
    userId: '01926a00-0000-7000-8000-000000000005',
    nome: null,
    email: 'visitante@exemplo.test',
    celular: '+5500000000005',
    tipoDeConta: 'visitante',
    perfil: 'visitante',
    nivel: 'tudo',
    aparelhoConfiavel: 'aparelho-visitante',
    conselho: null,
  },
  revogado: {
    userId: '01926a00-0000-7000-8000-000000000006',
    nome: 'Rui Távora Lins',
    email: 'revogado@exemplo.test',
    celular: '+5500000000006',
    tipoDeConta: 'profissional',
    perfil: 'revogado',
    nivel: null,
    aparelhoConfiavel: 'aparelho-revogado',
    conselho: null,
  },
  /** Conta de família já criada e sem nenhuma criança: a primeira tela é "Criar o histórico". */
  nova: {
    userId: '01926a00-0000-7000-8000-000000000007',
    nome: null,
    email: 'nova@exemplo.test',
    celular: '+5500000000007',
    tipoDeConta: 'responsavel',
    perfil: null,
    nivel: null,
    aparelhoConfiavel: 'aparelho-nova',
    conselho: null,
  },
} as const satisfies Record<string, Pessoa>

export type ChaveDaPessoa = keyof typeof PESSOAS

/** A criança do estado "base", com vínculo da família já aprovado. */
export const CRIANCA = {
  childId: '01926a00-0000-7000-8000-0000000000c1',
  nome: 'Benício Pedrassi Ervedal',
  dataNascimento: '2017-08-31',
} as const

/**
 * As outras sete crianças que a médica acompanha no estado "base" (maquete 60-entrar, criancas-fio-c). Só existem
 * para a lista: sem família na conta de teste, sem cartão. Leocádia tem dois laudos esperando a médica.
 */
export const OUTRAS_CRIANCAS = [
  { childId: '01926a00-0000-7000-8000-0000000000c2', nome: 'Leocádia Morvante Isquel', dataNascimento: '2016-02-14', nivel: 'tudo' },
  { childId: '01926a00-0000-7000-8000-0000000000c3', nome: 'Cassiana Fervel Ostrino', dataNascimento: '2018-05-03', nivel: 'tudo' },
  { childId: '01926a00-0000-7000-8000-0000000000c4', nome: 'Eurico Malvesse Dornal', dataNascimento: '2015-11-21', nivel: 'essencial' },
  { childId: '01926a00-0000-7000-8000-0000000000c5', nome: 'Jacira Olvenda Damarel', dataNascimento: '2019-07-09', nivel: 'tudo' },
  { childId: '01926a00-0000-7000-8000-0000000000c6', nome: 'Odélia Brunsvik Taranel', dataNascimento: '2017-01-30', nivel: 'essencial' },
  { childId: '01926a00-0000-7000-8000-0000000000c7', nome: 'Teodoro Ambrisel Corvanha', dataNascimento: '2016-09-12', nivel: 'essencial' },
  { childId: '01926a00-0000-7000-8000-0000000000c8', nome: 'Vitório Anseles Purdan', dataNascimento: '2018-12-05', nivel: 'tudo' },
] as const

// ------------------------------------------------------------------------------------------------
// Cenários de envio. Cada envio de laudo segue um; o relógio da leitura decide em que ponto ele está.
// ------------------------------------------------------------------------------------------------

/**
 * Marcos da leitura, em milissegundos do relógio da leitura desde o envio (DUPLO_VELOCIDADE acelera).
 * recebido até `limpando`; limpando até `aguardandoLeitura`; página lendo a partir de `lendo`; pronta em `pronta`.
 */
export const TEMPOS = {
  limpando: 1_500,
  recusa: 2_500,
  aguardandoLeitura: 3_000,
  lendo: 4_500,
  pronta: 9_000,
  segundaPagina: 30_000,
  /** Na cena, a página 2 termina pouco depois da 1, para o "lendo" da página 2 aparecer sem fazer esperar. */
  segundaPaginaDaCena: 13_500,
} as const

export interface PaginaDoCenario extends PaginaDoLaudo {
  /** Quando a página sai de "aguardando" e passa a "lendo". */
  lendoEm: number
  /** Quando a página termina. Nulo: nunca termina (cenário "preso"). */
  prontaEm: number | null
  /** A página termina como "falhou" em vez de "pronta". */
  falha?: true
}

export interface Cenario {
  nome: NomeDoCenario
  descricao: string
  /** O envio nem chega a virar documento: o back responde este erro. */
  erroNoEnvio?: 'motor_indisponivel' | 'motor_ocupado' | 'motor_falhou'
  /** O motor recusa o arquivo (antes de terminar a limpeza). */
  recusa?: Recusa
  documento: DocumentoDoLaudo
  paginas: PaginaDoCenario[]
}

export const NOMES_DOS_CENARIOS = [
  'cena',
  'unidade',
  'barrado',
  'pagina-inteira',
  'tudo-certo',
  'duas-paginas',
  'sem-data',
  'nome-diferente',
  'sem-leitura',
  'recusado',
  'preso',
  'motor-fora',
  'motor-ocupado',
  'motor-falhou',
  'nao-reconhecido',
  'sem-unidade',
] as const
export type NomeDoCenario = (typeof NOMES_DOS_CENARIOS)[number]

/** Sem /__duplo/proximo-envio e sem pista no arquivo, o envio segue este: a cena do vídeo. */
export const CENARIO_PADRAO: NomeDoCenario = 'cena'

function pagina(imagem: string, itens: ItemDoMotor[], prontaEm: number | null = TEMPOS.pronta): PaginaDoCenario {
  return { imagem, itens, lendoEm: TEMPOS.lendo, prontaEm }
}

function trocar(itens: ItemDoMotor[], exameId: string, troca: Partial<ItemDoMotor>): ItemDoMotor[] {
  return itens.map((item) => (item.exameId === exameId ? { ...item, ...troca } : item))
}

const laudo01 = () => numerar(ITENS_DO_LAUDO_01)
const laudo02 = () => numerar(ITENS_DO_LAUDO_02)

/**
 * Item em "confirmar". No acervo real do motor todo item nessa situação chega sem valor e sem unidade padrão:
 * com exame reconhecido, o back só aceita "corrigido" ou nao_e_exame ("certo" dá 400 decisao_invalida).
 */
const EM_DUVIDA = { valorPadrao: null, unidadePadrao: null, situacao: 'confirmar' } as const

/** Laudo 01 com todos os itens em "confirmar": página suspeita, mais três leituras com problema próprio. */
function paginaInteiraEmDuvida(): ItemDoMotor[] {
  return laudo01().map((item) => {
    if (item.exameId === 'hemoglobina_glicada') {
      return { ...item, impresso: { ...item.impresso, valor: '51' }, valor: 51, ...EM_DUVIDA, motivos: ['fora_da_faixa_plausivel'] }
    }
    if (item.exameId === 'creatinina') {
      return { ...item, impresso: { ...item.impresso, valor: '042' }, valor: 42, ...EM_DUVIDA, motivos: ['fora_da_faixa_plausivel'] }
    }
    if (item.exameId === 'insulina') {
      return {
        ...item,
        impresso: { ...item.impresso, unidade: 'uUl/mL' },
        unidade: 'uUl/mL',
        ...EM_DUVIDA,
        motivos: ['unidade_incompativel'],
      }
    }
    return { ...item, ...EM_DUVIDA, motivos: ['pagina_suspeita'] }
  })
}

/** O GAMA GT do laudo 01 com o nome que o leitor não reconheceu: sem exame, só aceita nao_e_exame. */
function gamaGtNaoReconhecida(itens: ItemDoMotor[]): ItemDoMotor[] {
  return trocar(itens, 'ggt', {
    exameId: null,
    valorPadrao: null,
    unidadePadrao: null,
    situacao: 'confirmar',
    motivos: ['nome_nao_reconhecido'],
  })
}

export const CENARIOS: readonly Cenario[] = [
  {
    nome: 'cena',
    descricao:
      'A cena do vídeo. Laudo 01 com 2 páginas: na página 1 (17 valores, 15 sem dúvida), a hemoglobina glicada impressa ' +
      '5,1 foi lida como 51 (fora_da_faixa_plausivel) e o GAMA GT veio com nome não reconhecido (só nao_e_exame); a ' +
      'página 2 tem 6 valores sem dúvida e fica pronta logo depois da 1. Confirmado com 5,1 e GAMA GT fora da curva: ' +
      '22 valores em Exames e 1 guardado sem gráfico.',
    documento: DOCUMENTO_DO_LAUDO_01,
    paginas: [
      pagina(
        'laudo01-p1.png',
        gamaGtNaoReconhecida(
          trocar(laudo01(), 'hemoglobina_glicada', {
            impresso: { exame: 'HEMOGLOBINA GLICADA (HbA1c)', valor: '51', unidade: '%', referencia: '4,0 a 5,6 %' },
            valor: 51,
            ...EM_DUVIDA,
            motivos: ['fora_da_faixa_plausivel'],
          }),
        ),
      ),
      { imagem: 'laudo01-p2.png', itens: numerar(ITENS_DO_LAUDO_01_PAGINA_2), lendoEm: TEMPOS.pronta, prontaEm: TEMPOS.segundaPaginaDaCena },
    ],
  },
  {
    nome: 'unidade',
    descricao:
      'Laudo 02 em que as plaquetas impressas 323 x10³/µL foram lidas como 353 (fora_da_faixa_plausivel): a pessoa ' +
      'digita 323 na unidade do papel e o valor é guardado como 323.000 /mm³, a unidade das plaquetas em Exames.',
    documento: DOCUMENTO_DO_LAUDO_02,
    paginas: [
      pagina(
        'laudo02-p1.png',
        trocar(laudo02(), 'plaquetas', {
          impresso: { exame: 'Contagem de plaquetas', valor: '353', unidade: 'x10³/µL', referencia: '150 - 450' },
          valor: 353,
          ...EM_DUVIDA,
          motivos: ['fora_da_faixa_plausivel'],
        }),
      ),
    ],
  },
  {
    nome: 'barrado',
    descricao:
      'Laudo 01. A hemoglobina glicada impressa 5,1 foi lida como 51: um item em "confirmar" por fora_da_faixa_plausivel, ' +
      'sem valor nem unidade padrão (como todo item em "confirmar" do acervo real). "certo" dá 400; a pessoa olha a ' +
      'imagem e corrige para 5,1.',
    documento: DOCUMENTO_DO_LAUDO_01,
    paginas: [
      pagina(
        'laudo01-p1.png',
        trocar(laudo01(), 'hemoglobina_glicada', {
          impresso: { exame: 'HEMOGLOBINA GLICADA (HbA1c)', valor: '51', unidade: '%', referencia: '4,0 a 5,6 %' },
          valor: 51,
          ...EM_DUVIDA,
          motivos: ['fora_da_faixa_plausivel'],
        }),
      ),
    ],
  },
  {
    nome: 'pagina-inteira',
    descricao:
      'Laudo 01 com a página inteira em "confirmar" (17 itens): a maioria por pagina_suspeita; a hemoglobina glicada ' +
      'lida como 51 e a creatinina lida como 42 por fora_da_faixa_plausivel; a unidade da insulina lida como "uUl/mL" ' +
      'por unidade_incompativel. Todos sem valor nem unidade padrão: cada item pede "corrigido" ou nao_e_exame.',
    documento: DOCUMENTO_DO_LAUDO_01,
    paginas: [pagina('laudo01-p1.png', paginaInteiraEmDuvida())],
  },
  {
    nome: 'tudo-certo',
    descricao: 'Laudo 02 sem item em dúvida. Ainda assim a página precisa ser confirmada.',
    documento: DOCUMENTO_DO_LAUDO_02,
    paginas: [pagina('laudo02-p1.png', laudo02())],
  },
  {
    nome: 'duas-paginas',
    descricao:
      'Laudo 01 com a página 2 (gerada). A página 1 fica pronta no tempo normal; a 2 atrasa. ' +
      'Dá para confirmar a página 1 enquanto a 2 ainda lê.',
    documento: DOCUMENTO_DO_LAUDO_01,
    paginas: [
      pagina('laudo01-p1.png', laudo01()),
      { imagem: 'laudo01-p2.png', itens: numerar(ITENS_DO_LAUDO_01_PAGINA_2), lendoEm: TEMPOS.pronta, prontaEm: TEMPOS.segundaPagina },
    ],
  },
  {
    nome: 'sem-data',
    descricao: 'Laudo 02 em que o motor não achou a data da coleta: a pessoa informa a data ao confirmar.',
    documento: { ...DOCUMENTO_DO_LAUDO_02, dataColeta: { valor: null, situacao: 'confirmar', motivos: ['sem_data_de_coleta'] } },
    paginas: [pagina('laudo02-p1.png', laudo02())],
  },
  {
    nome: 'nome-diferente',
    descricao: 'Laudo 02 com o nome do paciente lido com uma letra a menos: nomeConfere falso (só aviso).',
    documento: { ...DOCUMENTO_DO_LAUDO_02, paciente: 'Benicio Pedrasi Ervedal' },
    paginas: [pagina('laudo02-p1.png', laudo02())],
  },
  {
    nome: 'sem-leitura',
    descricao: 'A leitura da única página falhou: o documento vai para sem_leitura_automatica e aceita o registro à mão.',
    documento: { laboratorio: null, paciente: null, dataColeta: null, dataLiberacao: null },
    paginas: [{ ...pagina('laudo01-p1.png', []), falha: true }],
  },
  {
    nome: 'recusado',
    descricao: 'O motor recusa o arquivo durante a limpeza (código nao_abriu, ou o pedido em /__duplo/proximo-envio).',
    recusa: 'nao_abriu',
    documento: DOCUMENTO_DO_LAUDO_01,
    paginas: [pagina('laudo01-p1.png', laudo01())],
  },
  {
    nome: 'preso',
    descricao: 'Laudo 02 que fica em "lendo" para sempre, para a tela testar o limite de espera.',
    documento: DOCUMENTO_DO_LAUDO_02,
    paginas: [pagina('laudo02-p1.png', laudo02(), null)],
  },
  {
    nome: 'motor-fora',
    descricao: 'O leitor está fora do ar: o envio responde 503 motor_indisponivel e nenhum documento nasce.',
    erroNoEnvio: 'motor_indisponivel',
    documento: DOCUMENTO_DO_LAUDO_01,
    paginas: [],
  },
  {
    nome: 'motor-ocupado',
    descricao: 'O leitor está ocupado: o envio responde 503 motor_ocupado.',
    erroNoEnvio: 'motor_ocupado',
    documento: DOCUMENTO_DO_LAUDO_01,
    paginas: [],
  },
  {
    nome: 'motor-falhou',
    descricao: 'O leitor não aceitou o envio: 502 motor_falhou.',
    erroNoEnvio: 'motor_falhou',
    documento: DOCUMENTO_DO_LAUDO_01,
    paginas: [],
  },
  {
    nome: 'nao-reconhecido',
    descricao:
      'Laudo 01 em que o motor pegou a linha "Idade" do cabeçalho como item: sem exame reconhecido ' +
      '(nome_nao_reconhecido e valor_nao_numerico). Esse item só aceita nao_e_exame.',
    documento: DOCUMENTO_DO_LAUDO_01,
    paginas: [
      pagina(
        'laudo01-p1.png',
        numerar([
          {
            impresso: { exame: 'Idade', valor: '6 anos e 6 meses', unidade: null, referencia: null },
            exameId: null,
            valor: null,
            unidade: null,
            valorPadrao: null,
            unidadePadrao: null,
            situacao: 'confirmar',
            motivos: ['nome_nao_reconhecido', 'valor_nao_numerico'],
            ajustes: [],
          },
          ...ITENS_DO_LAUDO_01,
        ]),
      ),
    ],
  },
  {
    nome: 'sem-unidade',
    descricao:
      'Laudo 02 em que o sobrescrito de "x10³/µL" dos leucócitos foi lido como "x103/µL": unidade_incompativel, ' +
      'sem valor nem unidade padrão. Não aceita "certo"; aceita "corrigido" (valor em /mm³) ou nao_e_exame.',
    documento: DOCUMENTO_DO_LAUDO_02,
    paginas: [
      pagina(
        'laudo02-p1.png',
        trocar(laudo02(), 'leucocitos', {
          impresso: {
            exame: 'Leucócitos totais',
            valor: '5,21',
            unidade: 'x103/µL',
            referencia: 'Até 11 anos: 4,50 - 13,50\n12 a 17 anos: 4,50 - 13,00',
          },
          unidade: 'x103/µL',
          valorPadrao: null,
          unidadePadrao: null,
          situacao: 'confirmar',
          motivos: ['unidade_incompativel'],
        }),
      ),
    ],
  },
]

export function cenarioPorNome(nome: string): Cenario | null {
  return CENARIOS.find((cenario) => cenario.nome === nome) ?? null
}

/**
 * O back nunca lê o nome do arquivo (D38) e o front manda o PDF cru, sem nome. Por isso a pista vem do conteúdo:
 * o texto "laudo01"/"laudo02" (ou o nome do laboratório) nos metadados do PDF ou num Content-Disposition, se vier.
 */
export function cenarioPeloArquivo(corpo: Uint8Array, contentDisposition: string | undefined): NomeDoCenario | null {
  const pedacos = [contentDisposition ?? '']
  const bytes = Buffer.from(corpo.buffer, corpo.byteOffset, corpo.byteLength)
  pedacos.push(bytes.subarray(0, 65_536).toString('latin1'))
  if (bytes.length > 65_536) pedacos.push(bytes.subarray(Math.max(65_536, bytes.length - 65_536)).toString('latin1'))
  const texto = pedacos.join('\n').toLowerCase()
  if (texto.includes('laudo01') || texto.includes('quelvara')) return 'cena'
  if (texto.includes('laudo02') || texto.includes('lumeral')) return 'tudo-certo'
  return null
}
