// Os estados iniciais do duplo, com os dados fictícios das maquetes (web/maquetes/ideias/LEIA.md).
// "base": a família com Benício já aprovado; a médica (nível tudo, selo verificado) com mais sete crianças; Taíssa
// (essencial, sem selo); a escola; um visitante; um profissional revogado; e uma conta de família sem criança.
// Linha do tempo do Benício: dois laudos da família de 2023 (o de abril a médica já conferiu também, o de outubro
// ainda espera por ela), o relatório de fonoaudiologia registrado à mão por Taíssa e o hemograma da Lumeral que a
// médica enviou e entrou conferido. Mais dois avisos (da médica, com o ciente da escola; da família, novo), cinco
// observações da escola e o cartão "sobre a criança". Leocádia tem dois laudos esperando a médica.
// "vazio": as mesmas contas, nenhuma criança.
import { CRIANCA, OUTRAS_CRIANCAS, PESSOAS, type Pessoa } from './cenarios.ts'
import { pessoasDaCrianca } from './acesso.ts'
import { montarLaudo, type PedidoDeLaudo } from './laudo-pronto.ts'
import { estadoVazio, type Estado } from './tipos.ts'

export const ESTADOS = ['base', 'vazio'] as const
export type NomeDoEstado = (typeof ESTADOS)[number]

const em = (iso: string) => Date.parse(iso)

/** Selos valem até longe: o duplo não deve vencer sozinho com o passar do tempo. */
const SELO_VALIDO_ATE = em('2099-12-31T23:59:59Z')

/** Identificadores fixos do estado "base", para o depurador e os testes acharem as mesmas coisas sempre. */
export const IDS_DO_ESTADO_BASE = {
  documentoAntigoDeAbril: '01926a00-0000-7000-8000-0000000000d1',
  documentoAntigoDeOutubro: '01926a00-0000-7000-8000-0000000000d2',
  documentoDaLumeral: '01926a00-0000-7000-8000-0000000000d3',
  documentoDaFonoaudiologia: '01926a00-0000-7000-8000-0000000000d4',
  documentosDaLeocadia: ['01926a00-0000-7000-8000-0000000000d5', '01926a00-0000-7000-8000-0000000000d6'],
  alerta: '01926a00-0000-7000-8000-0000000000a1',
  alertaDaFamilia: '01926a00-0000-7000-8000-0000000000a2',
  observacao: '01926a00-0000-7000-8000-0000000000b1',
  sobre: '01926a00-0000-7000-8000-0000000000e1',
} as const

/** O cartão "sobre a criança" que a família escreveu (linhas "Título: texto"). */
export const SOBRE_DO_BENICIO = [
  'Comunicação: Frases curtas, com apoio visual.',
  'O que acalma: Fone abafador e um canto calmo.',
  'Numa crise: Levar para um lugar calmo e falar baixo. Não segurar pelo braço.',
  'Restrição alimentar: Nenhuma.',
].join('\n')

export function criarEstado(nome: NomeDoEstado, novoId: () => string, protocolo: () => string): Estado {
  const estado = estadoVazio(nome)
  for (const pessoa of Object.values(PESSOAS) as Pessoa[]) {
    estado.usuarios.push({
      id: pessoa.userId,
      tipo: pessoa.tipoDeConta,
      nome: pessoa.nome,
      email: pessoa.email,
      celular: pessoa.celular,
      criadoEm: em('2023-03-01T12:00:00Z'),
      selo: pessoa.conselho ? { conselho: pessoa.conselho, validoAte: SELO_VALIDO_ATE } : null,
    })
    estado.aparelhos.push({ usuarioId: pessoa.userId, aparelho: pessoa.aparelhoConfiavel, confiavelEm: em('2023-03-01T12:00:00Z') })
  }
  if (nome === 'base') montarBase(estado, novoId, protocolo)
  return estado
}

function montarBase(estado: Estado, novoId: () => string, protocolo: () => string): void {
  const crianca = CRIANCA.childId
  estado.criancas.push({
    id: crianca,
    nome: CRIANCA.nome,
    nascimento: CRIANCA.dataNascimento,
    criadaPor: PESSOAS.familia.userId,
    criadaEm: em('2023-03-02T12:00:00Z'),
  })
  estado.responsaveis.push({
    criancaId: crianca,
    usuarioId: PESSOAS.familia.userId,
    prova: 'aprovado',
    removidoEm: null,
    criadoEm: em('2023-03-02T12:00:00Z'),
  })

  const conceder = (
    criancaId: string,
    pessoa: Pessoa,
    nivel: 'tudo' | 'essencial',
    tipo: 'convite' | 'visita',
    concedidaEm: string,
    revogadaEm: string | null = null,
  ) =>
    estado.concessoes.push({
      id: novoId(),
      criancaId,
      usuarioId: pessoa.userId,
      nivel,
      tipo,
      concedidaEm: em(concedidaEm),
      revogadaEm: revogadaEm === null ? null : em(revogadaEm),
      venceEm: null,
    })
  conceder(crianca, PESSOAS.medica, 'tudo', 'convite', '2023-03-10T12:00:00Z')
  conceder(crianca, PESSOAS.revogado, 'essencial', 'convite', '2023-05-01T12:00:00Z', '2024-06-01T12:00:00Z')
  conceder(crianca, PESSOAS.profissional, 'essencial', 'convite', '2024-01-15T12:00:00Z')
  conceder(crianca, PESSOAS.escola, 'essencial', 'convite', '2024-02-01T12:00:00Z')
  conceder(crianca, PESSOAS.visitante, 'tudo', 'visita', '2026-11-20T12:00:00Z')

  // As outras crianças da médica: só a criança e o acesso dela (criadas depois do Benício, na ordem da lista).
  for (const [i, outra] of OUTRAS_CRIANCAS.entries()) {
    estado.criancas.push({
      id: outra.childId,
      nome: outra.nome,
      nascimento: outra.dataNascimento,
      criadaPor: PESSOAS.familia.userId,
      criadaEm: em('2023-06-01T12:00:00Z') + i * 86_400_000,
    })
    conceder(outra.childId, PESSOAS.medica, outra.nivel, 'convite', '2024-03-01T12:00:00Z')
  }

  estado.sobre.push({
    id: IDS_DO_ESTADO_BASE.sobre,
    criancaId: crianca,
    conteudo: SOBRE_DO_BENICIO,
    autor: PESSOAS.familia.userId,
    criadoEm: em('2026-11-20T13:00:00Z'),
  })

  const laudo = (pedido: Omit<PedidoDeLaudo, 'protocolo' | 'pacienteImpresso' | 'criancaId'> & { criancaId?: string }) =>
    montarLaudo(
      estado,
      {
        criancaId: crianca,
        pacienteImpresso: null,
        protocolo: protocolo(),
        ...pedido,
      },
      novoId,
    )
  laudo({
    id: IDS_DO_ESTADO_BASE.documentoAntigoDeAbril,
    enviadoPor: PESSOAS.familia.userId,
    origem: 'familia',
    cenario: 'antigo-2023-04',
    enviadoEm: em('2023-04-13T12:00:00Z'),
    ate: 'conferido',
    validadoPor: { usuarioId: PESSOAS.medica.userId, em: em('2023-04-20T13:00:00Z') },
  })
  laudo({
    id: IDS_DO_ESTADO_BASE.documentoAntigoDeOutubro,
    enviadoPor: PESSOAS.familia.userId,
    origem: 'familia',
    cenario: 'antigo-2023-10',
    enviadoEm: em('2023-10-19T12:00:00Z'),
    ate: 'conferido',
  })
  laudo({
    id: IDS_DO_ESTADO_BASE.documentoDaFonoaudiologia,
    enviadoPor: PESSOAS.profissional.userId,
    origem: 'profissional',
    cenario: 'sem-leitura',
    enviadoEm: em('2025-09-08T14:00:00Z'),
    ate: 'lido',
    manual: { tipo: 'Relatório de fonoaudiologia', data: '2025-09-05' },
  })
  laudo({
    id: IDS_DO_ESTADO_BASE.documentoDaLumeral,
    enviadoPor: PESSOAS.medica.userId,
    origem: 'profissional',
    cenario: 'tudo-certo',
    enviadoEm: em('2026-11-26T12:40:00Z'),
    ate: 'conferido',
  })

  // Leocádia: dois laudos que a médica enviou e ainda não conferiu.
  const leocadia = OUTRAS_CRIANCAS[0]
  for (const [i, cenario] of (['cena', 'unidade'] as const).entries()) {
    montarLaudo(
      estado,
      {
        id: IDS_DO_ESTADO_BASE.documentosDaLeocadia[i] ?? novoId(),
        criancaId: leocadia.childId,
        enviadoPor: PESSOAS.medica.userId,
        origem: 'profissional',
        cenario,
        enviadoEm: em('2026-11-25T15:00:00Z') + i * 3_600_000,
        pacienteImpresso: leocadia.nome,
        protocolo: protocolo(),
        ate: 'lido',
      },
      novoId,
    )
  }

  avisar(estado, {
    id: IDS_DO_ESTADO_BASE.alerta,
    autor: PESSOAS.medica.userId,
    origem: 'profissional',
    texto: 'Retorno marcado para a primeira semana de dezembro. Levar a caderneta de vacinação.',
    criadoEm: em('2026-11-18T14:30:00Z'),
    cientes: { [PESSOAS.escola.userId]: em('2026-11-19T11:20:00Z') },
  })
  avisar(estado, {
    id: IDS_DO_ESTADO_BASE.alertaDaFamilia,
    autor: PESSOAS.familia.userId,
    origem: 'familia',
    texto: 'Benício dormiu pouco esta noite e pode chegar mais cansado. Se precisar, deixem ele descansar no canto calmo.',
    criadoEm: em('2026-11-27T10:30:00Z'),
    cientes: {},
  })

  const observacoes: [string, string, string][] = [
    ['2026-10-21T16:00:00Z', 'rotina', 'Chegou tranquilo e seguiu a rotina da manhã com o quadro de imagens.'],
    ['2026-10-30T16:00:00Z', 'alimentação', 'Comeu bem no lanche e experimentou a fruta nova.'],
    ['2026-11-05T16:00:00Z', 'socialização', 'Brincou com dois colegas no recreio, por iniciativa própria.'],
    ['2026-11-10T16:00:00Z', 'rotina', 'Participou da roda de conversa e ajudou a organizar os materiais.'],
    ['2026-11-24T16:00:00Z', 'sensorial', 'Usou o fone abafador na apresentação de música e ficou até o fim.'],
  ]
  for (const [i, [quando, tema, texto]] of observacoes.entries()) {
    estado.observacoes.push({
      id: i === 3 ? IDS_DO_ESTADO_BASE.observacao : novoId(),
      criancaId: crianca,
      autor: PESSOAS.escola.userId,
      tema,
      texto,
      criadaEm: em(quando),
    })
  }
}

/** Um aviso para todos que cuidam da criança, menos quem escreveu, com os cientes já marcados. */
function avisar(
  estado: Estado,
  aviso: {
    id: string
    autor: string
    origem: 'familia' | 'profissional'
    texto: string
    criadoEm: number
    cientes: Readonly<Record<string, number>>
  },
): void {
  estado.alertas.push({
    id: aviso.id,
    criancaId: CRIANCA.childId,
    autor: aviso.autor,
    origem: aviso.origem,
    texto: aviso.texto,
    criadoEm: aviso.criadoEm,
    encerradoEm: null,
  })
  for (const usuarioId of pessoasDaCrianca(estado, CRIANCA.childId, aviso.criadoEm)) {
    if (usuarioId === aviso.autor) continue
    estado.destinatarios.push({
      alertaId: aviso.id,
      usuarioId,
      criancaId: CRIANCA.childId,
      autor: aviso.autor,
      cienteEm: aviso.cientes[usuarioId] ?? null,
    })
  }
}
