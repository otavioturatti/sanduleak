// O que o front sabe pedir ao back, com nome de coisa que a tela faz. Cada função chama a porta (http.ts)
// e devolve o corpo já validado pelo contrato. As telas importam daqui e nunca de http.ts.
//
// Cuidados que valem para quem usa (o back grava no registro de acessos, que a família vê, cada leitura
// permitida):
// - não chamar a mesma leitura em laço: quem decide quando consultar de novo é src/dominio/envio/acompanhar.ts;
// - buscar a imagem de cada página uma vez e guardar na memória da tela;
// - nunca fazer uma chamada por item de lista.
import type * as e from '../../contrato/esquemas.ts'
import { ehErroDaApi, ehRotaInexistente } from './erros.ts'
import { criarPorta, type Porta } from './http.ts'

/** Resultado de abrir o link de entrada. */
export type EntradaPeloLink = { entrou: true } | { entrou: false; canal: string }

async function ouNuloSeNaoExiste<T>(pedido: Promise<{ corpo: T }>): Promise<T | null> {
  try {
    return (await pedido).corpo
  } catch (erro) {
    if (ehErroDaApi(erro) && erro.tipo === 'nao_encontrado') return null
    throw erro
  }
}

/** Nulo só quando a rota não existe neste back (404 do roteamento); o 404 do próprio back continua erro. */
async function seNaoExisteARota<T>(pedido: Promise<{ corpo: T }>): Promise<T | null> {
  try {
    return (await pedido).corpo
  } catch (erro) {
    if (ehRotaInexistente(erro)) return null
    throw erro
  }
}

export function criarCliente(porta: Porta = criarPorta()) {
  return {
    // ---- Entrada ----

    /** Pede o link de entrada. O back responde igual exista ou não a conta: a tela só diz "se existir, enviamos". */
    async pedirLink(dados: e.PedirLink): Promise<void> {
      await porta.pedir('pedirLink', { corpo: { ...dados } })
    },

    /** Abre o link. Em aparelho novo o back manda um código por SMS e a entrada só fecha em `confirmarAparelho`. */
    async confirmarLink(dados: e.ConfirmarLink): Promise<EntradaPeloLink> {
      const r = await porta.pedir('confirmarLink', { corpo: { ...dados } })
      return r.status === 202 ? { entrou: false, canal: r.corpo.canal } : { entrou: true }
    },

    async confirmarAparelho(dados: e.ConfirmarAparelho): Promise<void> {
      await porta.pedir('confirmarAparelho', { corpo: { ...dados } })
    },

    /** Pede o código do dia (vai por SMS). Sem ele o back não entrega download. */
    async pedirCodigoDoDia(): Promise<void> {
      await porta.pedir('codigoDoDia', { corpo: {} })
    },

    async confirmarCodigoDoDia(codigo: string): Promise<void> {
      await porta.pedir('codigoDoDia', { corpo: { codigo } })
    },

    async sair(): Promise<void> {
      await porta.pedir('sair')
    },

    /**
     * Quem sou eu. Existe no back da dev (d4f1cdb); no da demonstração não: devolve null, e quem chama descobre a sessão
     * pelo jeito antigo (a lista de crianças).
     */
    eu(sinal?: AbortSignal): Promise<e.Eu | null> {
      return ouNuloSeNaoExiste(porta.pedir('eu', { sinal }))
    },

    // ---- Crianças ----

    async minhasCriancas(cursor?: string | null, sinal?: AbortSignal): Promise<e.MinhasCriancas> {
      return (await porta.pedir('minhasCriancas', { consulta: { cursor }, sinal })).corpo
    },

    /** Cria o histórico com as duas provas. O vínculo nasce pendente até o time aprovar. */
    async criarHistorico(dados: e.CriarHistorico): Promise<e.CriancaCriada> {
      const formulario = new FormData()
      formulario.set('nome', dados.nome)
      formulario.set('dataNascimento', dados.dataNascimento)
      formulario.set('certidao', dados.certidao)
      formulario.set('documentoResponsavel', dados.documentoResponsavel)
      return (await porta.pedir('criarHistorico', { corpo: formulario })).corpo
    },

    async sobre(childId: string, sinal?: AbortSignal): Promise<e.SobreACrianca> {
      return (await porta.pedir('sobre', { parametros: { childId }, sinal })).corpo
    },

    async gravarSobre(childId: string, dados: e.GravarSobre): Promise<e.SobreGravado> {
      return (await porta.pedir('gravarSobre', { parametros: { childId }, corpo: { ...dados } })).corpo
    },

    /** LACUNA: ainda não existe no back. Devolve null enquanto a rota não existir. */
    pessoas(childId: string, sinal?: AbortSignal): Promise<e.Pessoas | null> {
      return ouNuloSeNaoExiste(porta.pedir('pessoas', { parametros: { childId }, sinal }))
    },

    // ---- Documento: enviar, acompanhar, conferir ----

    /**
     * Envia o laudo como está. O back não lê o nome do arquivo.
     * Envio que passa de 3 minutos volta como erro do leitor (`motor_indisponivel`).
     */
    async enviarDocumento(childId: string, arquivo: Blob, sinal?: AbortSignal): Promise<e.DocumentoEnviado> {
      return (await porta.pedir('enviarDocumento', { parametros: { childId }, corpo: arquivo, sinal })).corpo
    },

    async documento(documentId: string, sinal?: AbortSignal): Promise<e.Documento> {
      return (await porta.pedir('documento', { parametros: { documentId }, sinal })).corpo
    },

    /** Imagem de uma página (PNG). Buscar uma vez só: cada busca é registrada e chama o leitor. */
    async paginaDoDocumento(documentId: string, n: number, sinal?: AbortSignal): Promise<Blob> {
      return (await porta.pedir('paginaDoDocumento', { parametros: { documentId, n }, sinal })).corpo
    },

    async leituras(documentId: string, sinal?: AbortSignal): Promise<e.Leituras> {
      return (await porta.pedir('leituras', { parametros: { documentId }, sinal })).corpo
    },

    async decidir(readingId: string, dados: e.Decidir): Promise<void> {
      await porta.pedir('decidir', { parametros: { readingId }, corpo: { ...dados } })
    },

    async confirmarPagina(documentId: string, n: number, dados: e.ConfirmarPagina = {}): Promise<e.PaginaConfirmada> {
      return (await porta.pedir('confirmarPagina', { parametros: { documentId, n }, corpo: { ...dados } })).corpo
    },

    /**
     * LACUNA: uma confirmação para o laudo inteiro. No back de hoje a rota não existe (404 sem código): quem chama
     * (src/api/consultas.ts) confirma então página a página, no mesmo clique.
     */
    async confirmarLaudo(documentId: string, dados: e.ConfirmarLaudo = {}): Promise<e.PaginaConfirmada> {
      return (await porta.pedir('confirmarLaudo', { parametros: { documentId }, corpo: { ...dados } })).corpo
    },

    /**
     * Tira o laudo ainda não confirmado (back da dev, d4f1cdb). No back da demonstração a rota não existe: 404 sem
     * código, e lá `podeDescartar` nunca vem, então a tela não oferece.
     */
    async descartarLaudo(documentId: string): Promise<void> {
      await porta.pedir('descartarLaudo', { parametros: { documentId } })
    },

    /** "Conferir também": o profissional nível tudo valida o laudo que a família enviou (409 documento_de_profissional). */
    async conferirTambem(documentId: string): Promise<void> {
      await porta.pedir('conferirTambem', { parametros: { documentId } })
    },

    /** Para documento sem leitura automática: registra data e tipo informados por quem enviou. */
    async registrarManual(documentId: string, dados: e.RegistrarManual): Promise<e.ManualRegistrado> {
      return (await porta.pedir('registrarManual', { parametros: { documentId }, corpo: { ...dados } })).corpo
    },

    // ---- Exames e curva ----

    async exames(childId: string, sinal?: AbortSignal): Promise<e.Exames> {
      return (await porta.pedir('exames', { parametros: { childId }, sinal })).corpo
    },

    async serie(childId: string, exameId: string, sinal?: AbortSignal): Promise<e.Serie> {
      return (await porta.pedir('serie', { parametros: { childId, exameId }, sinal })).corpo
    },

    /**
     * Várias séries numa leitura só (back da dev, d4f1cdb); sem `exameIds`, todas. Só vêm os exames com ponto. No back
     * sem a rota (o da demonstração) devolve null.
     */
    series(childId: string, exameIds?: readonly string[], sinal?: AbortSignal): Promise<e.Series | null> {
      const codes = exameIds && exameIds.length > 0 ? exameIds.join(',') : undefined
      return seNaoExisteARota(porta.pedir('series', { parametros: { childId }, consulta: { codes }, sinal }))
    },

    // ---- Linha do tempo ----

    async linhaDoTempo(childId: string, cursor?: string | null, sinal?: AbortSignal): Promise<e.LinhaDoTempo> {
      return (await porta.pedir('linhaDoTempo', { parametros: { childId }, consulta: { cursor }, sinal })).corpo
    },

    // ---- Alertas e escola ----

    async alertas(childId: string, sinal?: AbortSignal): Promise<e.Alertas> {
      return (await porta.pedir('alertas', { parametros: { childId }, sinal })).corpo
    },

    async ciente(alertId: string): Promise<void> {
      await porta.pedir('ciente', { parametros: { alertId } })
    },

    async visaoDaEscola(childId: string, sinal?: AbortSignal): Promise<e.VisaoDaEscola> {
      return (await porta.pedir('visaoDaEscola', { parametros: { childId }, sinal })).corpo
    },

    async escreverObservacao(childId: string, dados: e.EscreverObservacao): Promise<e.ObservacaoCriada> {
      return (await porta.pedir('escreverObservacao', { parametros: { childId }, corpo: { ...dados } })).corpo
    },

    // ---- Baixar (pede o código do dia antes) ----

    async baixarCopiaLimpa(documentId: string): Promise<Blob> {
      return (await porta.pedir('baixarCopiaLimpa', { parametros: { documentId } })).corpo
    },

    async baixarLinhaDoTempo(childId: string): Promise<Blob> {
      return (await porta.pedir('baixarLinhaDoTempo', { parametros: { childId } })).corpo
    },
  }
}

export type Cliente = ReturnType<typeof criarCliente>
