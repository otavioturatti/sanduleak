// O núcleo do duplo: recebe um pedido já lido e devolve a resposta, sem rede, sem temporizador e sem ler o relógio
// do sistema (o relógio vem de fora). O caminho de cada pedido repete o pipeline do back (Sanduleak.Api/Program.cs):
//   checagem de origem (403) -> limite de login (429) -> sessão (401) -> rota (404/405 do framework)
//   -> corpo JSON (400/415 do framework) -> filtro de criança (404) -> código do dia (403) -> a rota.
// As rotas atendidas são as de ROTAS (contrato/rotas.ts); as marcadas como lacuna só existem com lacunas ligadas, e
// as marcadas `soNaDev` não existem no modo do back da demonstração.
import { randomBytes } from 'node:crypto'
import { ROTAS, PREFIXO, type NomeDaRota } from '../contrato/rotas.ts'
import {
  NEGADO,
  PERFIS_DA_MATRIZ,
  decidirAcesso,
  perfilNaCrianca,
  permissao,
  usuarioPorId,
  type Acao,
  type Permissao,
} from './acesso.ts'
import { CRIANCA, PESSOAS, cenarioPorNome } from './cenarios.ts'
import { confirmarSemDuvida } from './conferencia.ts'
import { ehADemonstracao, type BackVivo, type Configuracao, type Contexto, type PedidoDeEnvio } from './contexto.ts'
import { atenderControle, type Painel } from './controle.ts'
import { criarEstado, type NomeDoEstado } from './estado-inicial.ts'
import { montarLaudo } from './laudo-pronto.ts'
import {
  NOME_DO_COOKIE,
  cabecalho,
  lerCookies,
  lerCorpoJson,
  problemaDoBack,
  problemaDoFramework,
  type PedidoDoDuplo,
  type RespostaDoDuplo,
  type TipoDeCampo,
} from './http.ts'
import { STATUS_ACOMPANHADOS, sincronizar } from './motor.ts'
import { alertas, ciente, escreverObservacao, visaoDaEscola } from './rotas/alertas.ts'
import { baixarCopiaLimpa, baixarLinhaDoTempo, podeBaixarCopia } from './rotas/baixar.ts'
import { criarHistorico, gravarSobre, minhasCriancas, pessoas, sobre } from './rotas/criancas.ts'
import {
  conferirTambem,
  descartarLaudo,
  documento,
  enviarDocumento,
  paginaDoDocumento,
  registrarManual,
} from './rotas/documentos.ts'
import { abrirSessao, codigoDoDia, confirmarAparelho, confirmarLink, eu, pedirLink, sair } from './rotas/entrada.ts'
import { confirmarLaudo, confirmarPagina, decidir, exames, leituras, serie, series } from './rotas/exames.ts'
import { linhaDoTempo } from './rotas/linha.ts'
import type { Aviso, Estado } from './tipos.ts'
import { diaDeBrasilia, hash, instante, lerGuid, nomeDoArquivoDeAviso, uuidV4, uuidV7, type Aleatorio } from './util.ts'

export interface OpcoesDoNucleo {
  /** Relógio de base, em milissegundos. O núcleo soma a ele o que /__duplo/relogio adiantou. */
  relogio: () => number
  /** Imagens do acervo pelo nome do arquivo (o servidor e os testes leem duplo/acervo/). */
  imagens: Readonly<Record<string, Uint8Array>>
  origem?: string
  velocidade?: number
  limiteLogin?: number
  lacunas?: boolean
  /** Com as lacunas desligadas, qual back vivo imitar (padrão: o da dev). */
  back?: BackVivo
  estado?: NomeDoEstado
  cookieSeguro?: boolean
  aleatorio?: Aleatorio
  /** Chamado a cada aviso novo (o servidor grava o arquivo na caixa de saída). */
  aoAvisar?: (aviso: Aviso) => void
  /** Chamado ao reiniciar (o servidor esvazia a pasta da caixa de saída). */
  aoReiniciar?: () => void
  /**
   * Chamado a cada decisão do filtro de criança, como o registro de acessos do back guarda "permitido" e "negado".
   * Serve aos testes da matriz: pela resposta HTTP, um 404 da rota e um 404 do filtro são iguais de propósito.
   */
  aoFiltrar?: (registro: { rota: NomeDaRota; criancaId: string | null; perfil: string | null; permitido: boolean }) => void
}

export interface Nucleo {
  atender(pedido: PedidoDoDuplo): RespostaDoDuplo
  /** O instante do duplo (relógio de base mais o que foi adiantado). */
  agora(): number
  avisos(): readonly Aviso[]
}

interface Definicao {
  executar: (ctx: Contexto) => RespostaDoDuplo
  /** Ação da matriz: liga o filtro de criança (RequireChild). */
  acao?: Acao
  /**
   * A linha da matriz no back da demonstração, quando a rota pede lá outra ação. As leituras pedem
   * LeiturasDoDocumento (6ca5f58): CurvasDeExame mais "só os próprios" para o essencial e o revogado.
   */
  linhaNaDemonstracao?: readonly Permissao[]
  /** Campos do corpo JSON obrigatório da rota. */
  corpo?: Readonly<Record<string, TipoDeCampo>>
  /** AllowAnonymous. As outras rotas exigem sessão. */
  anonima?: true
  /**
   * LACUNA: nas rotas que pedem o código do dia, o back corrigido confere quem pode antes de pedir o código
   * (quem não pode leva 404 sem receber SMS). Só vale com as lacunas ligadas.
   */
  antesDoCodigo?: (ctx: Contexto) => boolean
}

/** O que cada rota do contrato faz no duplo. A ação de cada rota vem do .RequireChild dos *Endpoints.cs do back. */
export const DEFINICOES: Readonly<Record<NomeDaRota, Definicao>> = {
  pedirLink: { executar: pedirLink, corpo: { email: 'texto', celular: 'texto' }, anonima: true },
  confirmarLink: {
    executar: confirmarLink,
    corpo: { token: 'texto', deviceId: 'texto', dispositivoCompartilhado: 'booleano' },
    anonima: true,
  },
  confirmarAparelho: {
    executar: confirmarAparelho,
    corpo: { token: 'texto', deviceId: 'texto', codigo: 'texto', dispositivoCompartilhado: 'booleano' },
    anonima: true,
  },
  codigoDoDia: { executar: codigoDoDia, corpo: { codigo: 'texto' } },
  sair: { executar: sair },
  eu: { executar: eu },
  minhasCriancas: { executar: minhasCriancas },
  criarHistorico: { executar: criarHistorico },
  sobre: { executar: sobre, acao: 'ResumoECartao' },
  gravarSobre: { executar: gravarSobre, acao: 'EditarSobreACrianca', corpo: { conteudo: 'texto' } },
  pessoas: { executar: pessoas, acao: 'ResumoECartao' },
  enviarDocumento: { executar: enviarDocumento, acao: 'EnviarDocumento' },
  documento: { executar: documento, acao: 'ResumoECartao' },
  paginaDoDocumento: { executar: paginaDoDocumento, acao: 'CopiaLimpa' },
  leituras: { executar: leituras, acao: 'CurvasDeExame', linhaNaDemonstracao: ['sim', 'sim', 'so_proprios', 'nao', 'sim', 'so_proprios'] },
  decidir: {
    executar: decidir,
    acao: 'ConfirmarLeitura',
    corpo: { decisao: 'texto', valorCorrigido: 'decimal', unidadeCorrigida: 'texto' },
  },
  confirmarPagina: { executar: confirmarPagina, acao: 'ConfirmarLeitura', corpo: { dataColeta: 'texto' } },
  confirmarLaudo: { executar: confirmarLaudo, acao: 'ConfirmarLeitura', corpo: { dataColeta: 'texto' } },
  descartarLaudo: { executar: descartarLaudo, acao: 'DescartarDocumento' },
  conferirTambem: { executar: conferirTambem, acao: 'CurvasDeExame' },
  registrarManual: { executar: registrarManual, acao: 'EnviarDocumento', corpo: { data: 'texto', tipo: 'texto' } },
  exames: { executar: exames, acao: 'CurvasDeExame' },
  serie: { executar: serie, acao: 'CurvasDeExame' },
  series: { executar: series, acao: 'CurvasDeExame' },
  linhaDoTempo: { executar: linhaDoTempo, acao: 'ResumoDosRelatorios' },
  alertas: { executar: alertas, acao: 'LerAlertas' },
  ciente: { executar: ciente, acao: 'LerAlertas' },
  visaoDaEscola: { executar: visaoDaEscola, acao: 'VisaoDaEscola' },
  escreverObservacao: { executar: escreverObservacao, acao: 'EscreverObservacao', corpo: { tema: 'texto', texto: 'texto' } },
  baixarCopiaLimpa: { executar: baixarCopiaLimpa, acao: 'Baixar', antesDoCodigo: podeBaixarCopia },
  baixarLinhaDoTempo: { executar: baixarLinhaDoTempo, acao: 'Baixar' },
}

const IDS_DE_RECURSO = new Set(['childId', 'documentId', 'readingId', 'alertId'])

interface RotaCompilada {
  nome: NomeDaRota
  metodo: string
  expressao: RegExp
  parametros: string[]
}

function escaparRegex(texto: string): string {
  return texto.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** O roteamento do ASP.NET não diferencia maiúsculas e aceita uma barra no fim. */
const ROTAS_COMPILADAS: readonly RotaCompilada[] = (Object.keys(ROTAS) as NomeDaRota[]).map((nome) => {
  const parametros: string[] = []
  const padrao = ROTAS[nome].caminho
    .split('/')
    .map((segmento) => {
      const achado = /^\{(\w+)\}$/.exec(segmento)
      if (!achado?.[1]) return escaparRegex(segmento)
      parametros.push(achado[1])
      return '([^/]+)'
    })
    .join('/')
  return { nome, metodo: ROTAS[nome].metodo, expressao: new RegExp(`^${escaparRegex(PREFIXO)}${padrao}/?$`, 'i'), parametros }
})

function decodificar(segmento: string): string {
  try {
    return decodeURIComponent(segmento)
  } catch {
    return segmento
  }
}

/** Casa o caminho com a rota e aplica as restrições do back ({id:guid}, {n:int:range(1,100)}). */
function casar(rota: RotaCompilada, caminho: string): Record<string, string> | null {
  const achado = rota.expressao.exec(caminho)
  if (!achado) return null
  const valores: Record<string, string> = {}
  for (const [i, nome] of rota.parametros.entries()) {
    const bruto = decodificar(achado[i + 1] ?? '')
    if (IDS_DE_RECURSO.has(nome)) {
      const guid = lerGuid(bruto)
      if (guid === null) return null
      valores[nome] = guid
    } else if (nome === 'n') {
      if (!/^\s*\+?\d+\s*$/.test(bruto)) return null
      const n = Number(bruto)
      if (n < 1 || n > 100) return null
      valores[nome] = String(n)
    } else {
      valores[nome] = bruto
    }
  }
  return valores
}

/** Limite de pedidos de login: janela fixa de um minuto por endereço, somada entre as rotas limitadas. */
class Limitador {
  private readonly janelas = new Map<string, { inicio: number; usados: number }>()

  permitir(endereco: string, agora: number, limite: number): boolean {
    let janela = this.janelas.get(endereco)
    if (!janela) {
      janela = { inicio: agora, usados: 0 }
      this.janelas.set(endereco, janela)
    } else if (agora - janela.inicio >= 60_000) {
      janela.inicio += Math.floor((agora - janela.inicio) / 60_000) * 60_000
      janela.usados = 0
    }
    if (janela.usados >= limite) return false
    janela.usados++
    return true
  }
}

/** ChildResolver: a criança dona do recurso da rota (o id na URL é só um pedido). */
function resolverCrianca(estado: Estado, parametros: Readonly<Record<string, string>>): string | null {
  if (parametros['childId']) return parametros['childId']
  if (parametros['documentId']) return estado.documentos.find((d) => d.id === parametros['documentId'])?.criancaId ?? null
  if (parametros['readingId']) {
    const leitura = estado.leituras.find((l) => l.id === parametros['readingId'])
    return leitura ? (estado.documentos.find((d) => d.id === leitura.documentoId)?.criancaId ?? null) : null
  }
  if (parametros['alertId']) return estado.alertas.find((a) => a.id === parametros['alertId'])?.criancaId ?? null
  return null
}

const MUDA = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

export function criarNucleo(opcoes: OpcoesDoNucleo): Nucleo {
  const aleatorio: Aleatorio = opcoes.aleatorio ?? ((n) => randomBytes(n))
  const estadoPadrao: NomeDoEstado = opcoes.estado ?? 'base'
  const lacunasPadrao = opcoes.lacunas ?? true
  const config: Configuracao = {
    origem: (opcoes.origem ?? 'http://localhost:5173').replace(/\/+$/, ''),
    velocidade: opcoes.velocidade ?? 1,
    limiteLogin: opcoes.limiteLogin ?? 300,
    lacunas: lacunasPadrao,
    back: opcoes.back ?? 'dev',
    cookieSeguro: opcoes.cookieSeguro ?? false,
  }
  const backPadrao = config.back
  let deslocamento = 0
  const agora = () => opcoes.relogio() + deslocamento
  const novoId = () => uuidV7(agora(), aleatorio)
  const protocolo = () => uuidV4(aleatorio)
  let estado = criarEstado(estadoPadrao, novoId, protocolo)
  let limitador = new Limitador()
  let proximoEnvio: PedidoDeEnvio | null = null

  /** O relógio da leitura anda até agora; com as lacunas, o laudo lido sem dúvida entra conferido. */
  function andar(momento: number): void {
    sincronizar(estado, momento, config.velocidade, novoId, (documento) => {
      if (config.lacunas) confirmarSemDuvida(estado, documento, momento, novoId)
    })
  }

  const painel: Painel = {
    reiniciar(nome, lacunas, back) {
      deslocamento = 0
      estado = criarEstado(nome ?? estadoPadrao, novoId, protocolo)
      config.lacunas = lacunas ?? lacunasPadrao
      config.back = back ?? backPadrao
      limitador = new Limitador()
      proximoEnvio = null
      opcoes.aoReiniciar?.()
    },
    pedirProximoEnvio(pedido) {
      proximoEnvio = pedido
    },
    avancar(ms) {
      deslocamento += ms
    },
    avisos: () => estado.avisos,
    entrarComo(chave) {
      const pessoa = PESSOAS[chave]
      const usuario = usuarioPorId(estado, pessoa.userId)
      if (!usuario) return null
      const saida = abrirSessao(contextoDeControle(), usuario, pessoa.aparelhoConfiavel)
      const cookie = saida.cabecalhos['set-cookie']
      return typeof cookie === 'string' ? cookie : null
    },
    criarLaudo(pedido) {
      const momento = agora()
      andar(momento)
      const pessoa = PESSOAS[pedido.pessoa]
      const crianca = estado.criancas.find((c) => c.id === pedido.childId)
      if (!crianca) return 'A criança não existe neste estado.'
      const perfil = perfilNaCrianca(estado, pessoa.userId, crianca.id, momento)
      if (perfil === null || permissao(perfil, 'EnviarDocumento') === 'nao') return 'Essa pessoa não envia laudo para essa criança.'
      const cenario = cenarioPorNome(pedido.cenario)
      if (!cenario || cenario.erroNoEnvio) return 'Cenário desconhecido, ou que não cria documento.'
      const documento = montarLaudo(
        estado,
        {
          id: novoId(),
          criancaId: crianca.id,
          enviadoPor: pessoa.userId,
          origem: perfil === 'responsavel' ? 'familia' : 'profissional',
          cenario: cenario.nome,
          // Recuado o bastante para a leitura do cenário já ter terminado no relógio.
          enviadoEm: momento - 600_000,
          pacienteImpresso: crianca.id === CRIANCA.childId ? null : crianca.nome,
          protocolo: protocolo(),
          ate: pedido.ate,
        },
        novoId,
      )
      if (config.lacunas) confirmarSemDuvida(estado, documento, momento, novoId)
      return { documentId: documento.id, childId: crianca.id, status: documento.status }
    },
    resumo() {
      andar(agora())
      return {
        estado: estado.nome,
        lacunas: config.lacunas,
        back: config.back,
        velocidade: config.velocidade,
        origem: config.origem,
        limiteLogin: config.limiteLogin,
        relogio: { agora: instante(agora()), adiantadoMs: deslocamento },
        proximoEnvio,
        contagens: {
          usuarios: estado.usuarios.length,
          criancas: estado.criancas.length,
          sessoesAtivas: [...estado.sessoes.values()].filter((s) => s.revogadaEm === null && s.venceEm > agora()).length,
          documentos: estado.documentos.length,
          leituras: estado.leituras.length,
          resultados: estado.resultados.length,
          entradas: estado.entradas.length,
          alertas: estado.alertas.length,
          avisos: estado.avisos.length,
        },
        criancas: estado.criancas.map((c) => ({ childId: c.id, nome: c.nome })),
        documentos: estado.documentos.map((d) => ({
          documentId: d.id,
          childId: d.criancaId,
          cenario: d.cenario,
          status: d.status,
          emAndamento: STATUS_ACOMPANHADOS.includes(d.status),
          enviadoEm: instante(d.enviadoEm),
          enviadoPor: usuarioPorId(estado, d.enviadoPor)?.email ?? null,
        })),
      }
    },
  }

  /** O contexto mínimo para as rotas de controle chamarem a abertura de sessão das rotas de entrada. */
  function contextoDeControle(): Contexto {
    return {
      estado,
      config,
      agora: agora(),
      pedido: { metodo: 'GET', caminho: '/__duplo/entrar', cabecalhos: {}, corpo: new Uint8Array(0), endereco: 'controle' },
      consulta: new URLSearchParams(),
      parametros: {},
      corpo: {},
      usuario: null,
      sessao: null,
      tokenDaSessao: null,
      acesso: NEGADO,
      criancaId: '',
      traceId: '',
      aleatorio,
      imagens: opcoes.imagens,
      novoId,
      avisar,
      consumirProximoEnvio: () => null,
    }
  }

  function avisar(canal: 'email' | 'sms', para: string, texto: string): void {
    const momento = agora()
    const aviso: Aviso = { arquivo: nomeDoArquivoDeAviso(momento, uuidV7(momento, aleatorio)), canal, para, texto, criadoEm: momento }
    estado.avisos.push(aviso)
    opcoes.aoAvisar?.(aviso)
  }

  function atender(pedido: PedidoDoDuplo): RespostaDoDuplo {
    const traceId = `00-${Buffer.from(aleatorio(16)).toString('hex')}-${Buffer.from(aleatorio(8)).toString('hex')}-00`
    const url = new URL(pedido.caminho, 'http://duplo.invalid')
    const caminho = url.pathname
    const metodo = pedido.metodo.toUpperCase()
    const accept = cabecalho(pedido, 'accept')
    const doFramework = (status: number, extras: Record<string, string> = {}) =>
      problemaDoFramework(status, traceId, accept, extras)

    if (caminho.startsWith('/__duplo/')) return atenderControle(pedido, caminho, painel)

    const momento = agora()
    andar(momento)

    // Roteamento (feito antes de tudo no ASP.NET; a resposta 404/405 só sai no fim do pipeline).
    let achada: { rota: RotaCompilada; parametros: Record<string, string> } | null = null
    const metodosDoCaminho = new Set<string>()
    for (const rota of ROTAS_COMPILADAS) {
      if ('lacuna' in ROTAS[rota.nome] && !config.lacunas) continue
      if ('soNaDev' in ROTAS[rota.nome] && ehADemonstracao(config)) continue
      const parametros = casar(rota, caminho)
      if (!parametros) continue
      metodosDoCaminho.add(rota.metodo)
      if (rota.metodo === metodo && !achada) achada = { rota, parametros }
    }

    // OriginCheckMiddleware: todo método que muda dado exige Origin igual a App:Origem.
    if (MUDA.has(metodo) && (cabecalho(pedido, 'origin') ?? '').replace(/\/+$/, '').toLowerCase() !== config.origem.toLowerCase()) {
      return problemaDoBack(403, 'origem_invalida', 'Origem do pedido não permitida.', traceId)
    }

    // Limitador (antes da autenticação, como no back).
    if (achada && 'limitada' in ROTAS[achada.rota.nome] && !limitador.permitir(pedido.endereco || 'desconhecido', momento, config.limiteLogin)) {
      return doFramework(429)
    }

    // Sessão (SessionAuthHandler): cookie com sessão viva no "banco".
    const tokenDaSessao = lerCookies(pedido).get(NOME_DO_COOKIE) || null
    const sessaoGuardada = tokenDaSessao ? estado.sessoes.get(hash(tokenDaSessao)) : undefined
    const sessao = sessaoGuardada && sessaoGuardada.revogadaEm === null && sessaoGuardada.venceEm > momento ? sessaoGuardada : null
    const usuario = sessao ? usuarioPorId(estado, sessao.usuarioId) : null

    if (!achada) {
      if (metodosDoCaminho.size > 0) return doFramework(405, { allow: [...metodosDoCaminho].join(', ') })
      return doFramework(404)
    }
    const definicao = DEFINICOES[achada.rota.nome]
    const rotaDoContrato = ROTAS[achada.rota.nome]
    if (!definicao.anonima && !usuario) return doFramework(401)

    // Corpo JSON (model binding das minimal APIs): acontece antes dos filtros de rota.
    let corpo: Record<string, string | number | boolean | null> = {}
    if (definicao.corpo) {
      const lido = lerCorpoJson(pedido, definicao.corpo)
      if (!lido.ok) return doFramework(lido.status)
      corpo = lido.valores
    }

    const ctx: Contexto = {
      estado,
      config,
      agora: momento,
      pedido,
      consulta: url.searchParams,
      parametros: achada.parametros,
      corpo,
      usuario,
      sessao,
      tokenDaSessao,
      acesso: NEGADO,
      criancaId: '',
      traceId,
      aleatorio,
      imagens: opcoes.imagens,
      novoId,
      avisar,
      consumirProximoEnvio() {
        const pedido = proximoEnvio
        proximoEnvio = null
        return pedido
      },
    }

    // RequireChildFilter: resolve a criança no servidor e aplica a matriz; negado é 404, igual a "não existe".
    if (definicao.acao && usuario) {
      const criancaId = resolverCrianca(estado, achada.parametros)
      let acesso = criancaId ? decidirAcesso(estado, usuario.id, criancaId, definicao.acao, momento) : NEGADO
      if (definicao.linhaNaDemonstracao && ehADemonstracao(config) && acesso.perfil !== null) {
        acesso = { perfil: acesso.perfil, permissao: definicao.linhaNaDemonstracao[PERFIS_DA_MATRIZ.indexOf(acesso.perfil)] ?? 'nao' }
      }
      const permitido = criancaId !== null && acesso.permissao !== 'nao'
      opcoes.aoFiltrar?.({ rota: achada.rota.nome, criancaId, perfil: acesso.perfil, permitido })
      if (!permitido || criancaId === null) return problemaDoBack(404, 'nao_encontrado', 'Não encontrado.', traceId)
      ctx.acesso = acesso
      ctx.criancaId = criancaId
    }

    // RequireStrongAuth: código do dia confirmado nesta sessão, hoje em Brasília (troca de canal não existe aqui).
    if ('pedeCodigoDoDia' in rotaDoContrato) {
      if (config.lacunas && definicao.antesDoCodigo && !definicao.antesDoCodigo(ctx)) {
        return problemaDoBack(404, 'nao_encontrado', 'Não encontrado.', traceId)
      }
      const confirmado = sessao?.confirmacaoForteEm ?? null
      if (confirmado === null || diaDeBrasilia(confirmado) !== diaDeBrasilia(momento)) {
        return problemaDoBack(403, 'codigo_do_dia', 'Confirme o código do dia para baixar.', traceId)
      }
    }

    return definicao.executar(ctx)
  }

  return { atender, agora, avisos: () => estado.avisos }
}
