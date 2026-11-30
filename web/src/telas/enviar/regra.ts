// As contas da tela de conferir que não são do back: o que o campo faz com o que foi digitado, o que a linha do valor
// decidido diz, o que falta para "Confirmar laudo" e o que entrou em Exames. Sem tela e sem rede.
// A regra do back (quais decisões valem, o que entra na curva, a conta da unidade) mora em src/dominio/envio e nos
// adaptadores de src/api: daqui só se chama. Nada aqui interpreta valor de exame: "igual ao lido" é comparação de
// número digitado, nunca juízo sobre a saúde.
import type { Decisao } from '../../../contrato/codigos.ts'
import { valorParaGuardar } from '../../api/consultas.ts'
import type { ErroDaApi } from '../../api/erros.ts'
import type { Conferencia, Documento, ItemDaConferencia, PendenciaDoLaudo } from '../../api/modelos.ts'
import { casasDe, lerNumeroDigitado, minusculaInicial, numero, numeroSemMilhar, plural } from '../../dominio/formatar.ts'

/** Espaço que não quebra entre o número e a unidade ("51 %"). */
export const JUNTO = ' '

export function formatarNumero(valor: number, casas?: number | null): string {
  return numero(valor, casas ?? casasDe(valor))
}

export function comUnidade(texto: string, unidade: string | null | undefined): string {
  return unidade ? `${texto}${JUNTO}${unidade}` : texto
}

/** "Hemoglobina glicada (HbA1c)" vira "Hemoglobina glicada" na linha recolhida. */
export function nomeCurto(nome: string): string {
  return nome.replace(/\s*\([^)]*\)\s*$/, '') || nome
}

/** O que o leitor leu, como a tela mostra ("51 %"). Sem número lido, o texto impresso. */
export function lidoNaTela(item: Pick<ItemDaConferencia, 'valorLido' | 'unidadeLida' | 'impresso'>): string | null {
  if (item.valorLido !== null) return comUnidade(formatarNumero(item.valorLido), item.unidadeLida ?? item.impresso.unidade)
  if (item.impresso.valor) return comUnidade(item.impresso.valor.slice(0, 40), item.impresso.unidade)
  return null
}

/** A referência impressa, como texto de uma linha e de tamanho limitado (é texto do laudo). */
export function referenciaNaTela(referencia: string | null): string | null {
  if (!referencia) return null
  const linha = referencia.replace(/\s*\n\s*/g, '; ').trim()
  return linha.length > 120 ? `${linha.slice(0, 117)}...` : linha
}

/** O valor que fica guardado (na unidade de Exames), como a tela mostra. */
export function guardadoNaTela(item: ItemDaConferencia, valor: number): string {
  return comUnidade(formatarNumero(valor, item.casasDecimais), item.unidadeGuardada)
}

/**
 * O número do papel a partir do guardado (na unidade de Exames): a conta de volta da unidade. Sem fator conhecido
 * (ou com fator zero, que não divide), o guardado já é o número do campo.
 */
export function valorNoPapel(item: Pick<ItemDaConferencia, 'fatorDoPapel'>, guardado: number): number {
  const noPapel = item.fatorDoPapel !== null && item.fatorDoPapel !== 0 ? guardado / item.fatorDoPapel : guardado
  return Number(noPapel.toPrecision(12))
}

/**
 * O valor que entra no campo ao mudar uma decisão: o guardado, de volta à unidade do papel, sem ponto de milhar. O que
 * a própria tela escreve no campo nunca cai na dúvida do ponto ("323000", nunca "323.000").
 */
export function valorParaOCampo(item: ItemDaConferencia): string {
  const guardado = item.decisao === 'corrigido' ? item.valorCorrigido : item.valorQueEntra
  if (guardado === null) return ''
  return numeroSemMilhar(valorNoPapel(item, guardado))
}

/**
 * O item aceita um número corrigido: o exame foi reconhecido e a unidade de Exames é conhecida. O back exige a
 * unidade junto com o valor corrigido, e ela tem de ser a de Exames; sem ela, a única decisão que o back aceita é
 * guardar sem gráfico ("não é exame").
 */
export function podeCorrigir(item: ItemDaConferencia): boolean {
  return item.decisoesPossiveis.includes('corrigido') && item.unidadeGuardada !== null && valorParaGuardar(item, 1) !== null
}

function mesmaUnidade(a: string, b: string): boolean {
  const normal = (u: string) => u.replace(/\s+/g, '').toLowerCase()
  return normal(a) === normal(b)
}

/**
 * O valor que o leitor converteu para a unidade de Exames, que "Certo" guarda. O modelo de hoje só diz qual é depois
 * da decisão "certo"; quando o item trouxer `valorConvertido`, a tela mostra antes. Sem saber o número, a tela não
 * oferece "Certo": ninguém aceita um valor que não vê.
 */
export function valorConvertidoDe(item: ItemDaConferencia): number | null {
  const doModelo = (item as ItemDaConferencia & { valorConvertido?: number | null }).valorConvertido
  if (doModelo !== undefined) return doModelo
  return item.decisao === 'certo' ? item.valorQueEntra : null
}

/** Como a pessoa decide este item. */
export type FormaDaDecisao =
  /**
   * Digita o número. `naUnidadeDoPapel`: o campo está na unidade impressa (com a conta conhecida, ou as duas iguais);
   * falso quando o papel não diz a unidade, e o rótulo então não afirma que é o valor do laudo.
   */
  | { tipo: 'campo'; naUnidadeDoPapel: boolean }
  /** Só guardar sem gráfico: o nome não foi reconhecido, ou a unidade de Exames não é conhecida. */
  | { tipo: 'sem_grafico' }
  /**
   * O papel traz outra unidade e a conversão não vem do back: a tela não aceita número digitado (ele seria guardado na
   * unidade errada). "Certo" guarda o que o leitor converteu, quando a tela sabe o número; senão, só sem gráfico.
   */
  | { tipo: 'sem_conversao'; noLaudo: string; emExames: string; convertido: number | null }

export function formaDaDecisao(item: ItemDaConferencia): FormaDaDecisao {
  if (!podeCorrigir(item) || item.unidadeGuardada === null) return { tipo: 'sem_grafico' }
  if (item.fatorDoPapel !== null) return { tipo: 'campo', naUnidadeDoPapel: true }
  const noLaudo = item.impresso.unidade ?? item.unidadeLida
  if (noLaudo === null) return { tipo: 'campo', naUnidadeDoPapel: false }
  if (mesmaUnidade(noLaudo, item.unidadeGuardada)) return { tipo: 'campo', naUnidadeDoPapel: true }
  const convertido = item.decisoesPossiveis.includes('certo') ? valorConvertidoDe(item) : null
  return { tipo: 'sem_conversao', noLaudo, emExames: item.unidadeGuardada, convertido }
}

/** O item tem campo de número (e, nos valores lidos sem dúvida, "Mudar"). */
export function podeDigitar(item: ItemDaConferencia): boolean {
  return formaDaDecisao(item).tipo === 'campo'
}

/** A única decisão possível é guardar sem gráfico (o item em dúvida vira uma linha com esse botão só). */
export function soSemGrafico(item: ItemDaConferencia): boolean {
  const forma = formaDaDecisao(item)
  return forma.tipo === 'sem_grafico' || (forma.tipo === 'sem_conversao' && forma.convertido === null)
}

function mesmoNumero(a: number, b: number): boolean {
  return Math.abs(a - b) < 1e-9 * Math.max(1, Math.abs(a), Math.abs(b))
}

/** Um número do campo e o que ele vira em Exames. */
export interface LeituraDoCampo {
  digitado: number
  valorCorrigido: number
}

export type AvaliacaoDoDigitado =
  | { tipo: 'vazio' }
  | { tipo: 'invalido' }
  /** O item não tem campo de número (formaDaDecisao): nada digitado é aceito. */
  | { tipo: 'sem_campo' }
  /** O mesmo número que o leitor deixou em dúvida por achar fora do plausível: a tela pergunta antes ("É 51 mesmo?"). */
  | { tipo: 'perguntar'; motivo: 'igual_ao_lido'; leitura: LeituraDoCampo }
  /**
   * Um ponto e três casas ("1.025"): pode ser decimal ou milhar. A tela não escolhe: as duas leituras vão como
   * respostas de mesmo peso. O valor que o leitor deixou em dúvida nunca desempata a própria dúvida.
   */
  | { tipo: 'perguntar'; motivo: 'ponto'; decimal: LeituraDoCampo; milhar: LeituraDoCampo }
  | { tipo: 'guardar'; digitado: number; valorCorrigido: number; igualAoLido: boolean }

export interface OpcoesDaAvaliacao {
  /** O número que a pessoa escolheu na pergunta ("Guardar 1,025 %", "Sim, guardar 51 %"): não pergunta de novo. */
  confirmado?: number | null
  /** Pergunta "É 51 mesmo?" quando o número é igual ao lido fora do plausível (padrão sim). */
  perguntarSeIgualAoLido?: boolean
}

/**
 * O que "Guardar" faz com o que foi digitado. Vírgula e ponto valem como decimal ("5,1", "5.1"); dois grupos de
 * milhar também valem ("1.250.000"). Um ponto e três casas ("1.025") nunca é guardado calado: a tela pergunta, com as
 * duas leituras. O valor que já está guardado, escrito de novo, guarda sem pergunta (a pessoa já respondeu).
 */
export function avaliarDigitado(item: ItemDaConferencia, texto: string, opcoes: OpcoesDaAvaliacao = {}): AvaliacaoDoDigitado {
  const { confirmado = null, perguntarSeIgualAoLido = true } = opcoes
  if (texto.trim() === '') return { tipo: 'vazio' }
  const lido = lerNumeroDigitado(texto)
  if (lido === null) return { tipo: 'invalido' }
  if (!podeDigitar(item)) return { tipo: 'sem_campo' }
  const noCampo = (digitado: number): LeituraDoCampo => ({ digitado, valorCorrigido: valorParaGuardar(item, digitado) ?? digitado })

  let digitado: number
  if (lido.tipo === 'ambiguo') {
    const escolhido = confirmado === null ? undefined : [lido.decimal, lido.milhar].find((n) => mesmoNumero(n, confirmado))
    if (escolhido === undefined) return { tipo: 'perguntar', motivo: 'ponto', decimal: noCampo(lido.decimal), milhar: noCampo(lido.milhar) }
    digitado = escolhido
  } else digitado = lido.valor

  const leitura = noCampo(digitado)
  const igualAoLido = item.valorLido !== null && mesmoNumero(digitado, item.valorLido)
  const jaConfirmou = confirmado !== null && mesmoNumero(confirmado, digitado)
  const guardadoAgora = item.decisao === 'corrigido' ? item.valorCorrigido : item.decisao === null ? null : item.valorQueEntra
  const jaGuardado = guardadoAgora !== null && mesmoNumero(guardadoAgora, leitura.valorCorrigido)
  if (igualAoLido && perguntarSeIgualAoLido && !jaConfirmou && !jaGuardado && item.motivos.includes('fora_da_faixa_plausivel')) {
    return { tipo: 'perguntar', motivo: 'igual_ao_lido', leitura }
  }
  return { tipo: 'guardar', ...leitura, igualAoLido }
}

/**
 * Um número do campo como a tela escreve na pergunta, com a unidade do campo: com ponto de milhar quando não há
 * dúvida; sem ele quando o ponto é justamente a dúvida ("1025 %", "1,025 %").
 */
export function digitadoNaTela(item: Pick<ItemDaConferencia, 'unidadeDoCampo'>, digitado: number, semMilhar = false): string {
  return comUnidade(semMilhar ? numeroSemMilhar(digitado) : formatarNumero(digitado), item.unidadeDoCampo)
}

/** O que a nota embaixo do campo diz enquanto a pessoa digita. */
export type NotaDoDigitado =
  /** Um ponto e três casas: as duas leituras, sem ponto de milhar ("1,025" e "1025"). Nada é proposto. */
  | { tipo: 'ponto'; decimal: string; milhar: string }
  /** A unidade do papel não é a de Exames e a conta é conhecida: o que será guardado ("323.000 /mm³"). */
  | { tipo: 'conversao'; guardado: string }

/** A nota do campo: as duas leituras do ponto, ou a conta da unidade. Nula quando não há o que dizer. */
export function notaDoDigitado(item: ItemDaConferencia, texto: string): NotaDoDigitado | null {
  if (!podeDigitar(item) || item.unidadeGuardada === null) return null
  const lido = lerNumeroDigitado(texto)
  if (lido === null) return null
  if (lido.tipo === 'ambiguo') return { tipo: 'ponto', decimal: numeroSemMilhar(lido.decimal), milhar: numeroSemMilhar(lido.milhar) }
  const conta =
    item.fatorDoPapel !== null &&
    item.unidadeDoCampo !== null &&
    !(mesmaUnidade(item.unidadeDoCampo, item.unidadeGuardada) && item.fatorDoPapel === 1)
  if (!conta) return null
  const guardado = valorParaGuardar(item, lido.valor)
  return guardado === null ? null : { tipo: 'conversao', guardado: guardadoNaTela(item, guardado) }
}

export interface ResumoDaDecisao {
  /** A primeira frase, em negrito: "Hemoglobina glicada: 5,1 %." */
  titulo: string
  /** A segunda: "O leitor tinha lido 51 %." */
  detalhe: string | null
  /** Numa linha só, para o grupo de decididos: "Glicose de jejum, igual ao que o leitor leu." */
  curto: string
  /** "Mudar": só para exame reconhecido (o nome não reconhecido só tem uma decisão). */
  podeMudar: boolean
}

/** O que a linha de um valor decidido diz. */
export function resumoDaDecisao(item: ItemDaConferencia): ResumoDaDecisao {
  const nome = nomeCurto(item.nome)
  const lido = lidoNaTela(item)
  if (!item.nomeReconhecido) {
    return {
      titulo: `${nome}: guardado sem gráfico.`,
      detalhe: lido ? `O leitor leu ${lido} e não reconheceu o nome.` : 'O leitor não reconheceu o nome.',
      curto: `${nome}: sem gráfico.`,
      podeMudar: false,
    }
  }
  const forma = formaDaDecisao(item)
  if (forma.tipo === 'sem_grafico') {
    // Sem a unidade de Exames, a única decisão possível é guardar sem gráfico: não há o que mudar.
    return {
      titulo: `${nome}: guardado sem gráfico.`,
      detalhe: lido ? `O leitor leu ${lido}. A unidade deste exame em Exames não é conhecida.` : 'A unidade deste exame em Exames não é conhecida.',
      curto: `${nome}: sem gráfico.`,
      podeMudar: false,
    }
  }
  if (forma.tipo === 'sem_conversao' && item.decisao !== 'certo') {
    // Sem a conversão, o número do papel não entra: guardado sem gráfico. "Mudar" só quando "Certo" também é possível.
    return {
      titulo: `${nome}: guardado sem gráfico.`,
      detalhe: lido ? `O leitor leu ${lido}. A conversão para ${forma.emExames} não é feita aqui.` : `A conversão para ${forma.emExames} não é feita aqui.`,
      curto: `${nome}: sem gráfico.`,
      podeMudar: forma.convertido !== null,
    }
  }
  if (forma.tipo === 'sem_conversao') {
    const convertido = item.valorQueEntra === null ? '' : guardadoNaTela(item, item.valorQueEntra)
    return {
      titulo: `${nome}: ${convertido}.`,
      detalhe: lido ? `O leitor leu ${lido} e converteu.` : 'Como o leitor converteu.',
      curto: `${nome}: ${convertido}.`,
      podeMudar: true,
    }
  }
  if (item.decisao === 'nao_e_exame') {
    return {
      titulo: `${nome}: não é exame.`,
      detalhe: lido ? `O leitor tinha lido ${lido}.` : null,
      curto: `${nome}: não é exame.`,
      podeMudar: true,
    }
  }
  const guardado = item.decisao === 'corrigido' ? item.valorCorrigido : item.valorQueEntra
  const valor = guardado === null ? '' : guardadoNaTela(item, guardado)
  const lidoGuardado = item.valorLido === null ? null : valorParaGuardar(item, item.valorLido)
  const igual = guardado !== null && lidoGuardado !== null && mesmoNumero(guardado, lidoGuardado)
  if (igual || item.decisao === 'certo') {
    return { titulo: `${nome}: ${valor}.`, detalhe: 'Igual ao que o leitor leu.', curto: `${nome}, igual ao que o leitor leu.`, podeMudar: true }
  }
  return {
    titulo: `${nome}: ${valor}.`,
    detalhe: lido ? `O leitor tinha lido ${lido}.` : null,
    curto: `${nome}: ${valor}.`,
    podeMudar: true,
  }
}

/** A linha do grupo de decididos: "Hemoglobina glicada: 5,1 %. GAMA GT: sem gráfico." */
export function resumoDosDecididos(itens: readonly ItemDaConferencia[]): string {
  const frases = itens.slice(0, 2).map((i) => resumoDaDecisao(i).curto)
  if (itens.length > 2) frases.push(`E mais ${itens.length - 2}.`)
  return frases.join(' ')
}

/**
 * O que falta para "Confirmar laudo", ao lado do botão desligado. Nulo: nada falta.
 * `nomePendente`: o nome impresso não confere e a pessoa ainda não disse que o laudo é da criança.
 */
export function oQueFalta(pendencias: readonly PendenciaDoLaudo[], nomePendente: boolean, telefone = false): string | null {
  if (pendencias.some((p) => p.tipo === 'leitura_em_andamento')) return 'A leitura ainda não terminou'
  const decisoes = pendencias.find((p) => p.tipo === 'decisoes')
  const n = decisoes?.tipo === 'decisoes' ? decisoes.itens.length : 0
  const data = pendencias.some((p) => p.tipo === 'data_da_coleta')
  if (nomePendente) {
    if (n > 0) return `Faltam o nome e ${plural(n, 'valor', 'valores')}`
    return data ? 'Faltam o nome e a data' : 'Falta o nome'
  }
  if (n > 0 && data) return `Faltam ${plural(n, 'decisão', 'decisões')} e a data`
  if (n > 0) return n === 1 ? 'Falta 1 decisão' : `Faltam ${n} decisões`
  if (data) return telefone ? 'Falta a data' : 'Falta a data da coleta'
  return null
}

/** O que pesa sobre "Confirmar laudo" além do que o back confere: o que a tela ainda está fazendo. */
export interface EstadoDaTela {
  /** Decisões que saíram e ainda não voltaram do back. */
  guardando: number
  /** O nome curto de cada valor cuja decisão voltou com falha e ainda não foi refeita nem desfeita. */
  naoGuardados: readonly string[]
  /** Depois de desistir de um valor que falhou, as leituras são buscadas de novo antes de o botão ligar. */
  relendo: boolean
  /** Um valor (em dúvida ou lido sem dúvida) está aberto para mudar e ainda não foi guardado. */
  mudandoValor: boolean
  /** A data da coleta está aberta para mudar. */
  mudandoData: boolean
}

/**
 * "Confirmar laudo" só liga quando o back já aceitou cada decisão: nada a caminho, nada que falhou, nada aberto.
 * `motivo` é a frase ao lado do botão desligado (nula: o botão liga). Primeiro o que o back recusaria
 * (`oQueFalta`), depois o que a tela ainda faz.
 */
export function estadoDoConfirmar(
  pendencias: readonly PendenciaDoLaudo[],
  nomePendente: boolean,
  tela: EstadoDaTela,
  telefone = false,
): { pode: boolean; motivo: string | null } {
  const falta = oQueFalta(pendencias, nomePendente, telefone)
  if (falta !== null) return { pode: false, motivo: falta }
  const naoGuardados = tela.naoGuardados
  if (naoGuardados.length > 0) {
    // "Não foi guardado: Hemoglobina glicada": o nome depois dos dois pontos, sem concordar com o gênero do exame.
    if (naoGuardados.length === 1) return { pode: false, motivo: `Não foi guardado: ${naoGuardados[0]}` }
    if (naoGuardados.length === 2) return { pode: false, motivo: `Não foram guardados: ${naoGuardados[0]} e ${naoGuardados[1]}` }
    return { pode: false, motivo: `${naoGuardados.length} valores não foram guardados` }
  }
  if (tela.guardando > 0) return { pode: false, motivo: 'Guardando a decisão' }
  if (tela.relendo) return { pode: false, motivo: 'Buscando o laudo de novo' }
  if (tela.mudandoValor) return { pode: false, motivo: 'Guarde ou cancele a mudança' }
  if (tela.mudandoData) return { pode: false, motivo: telefone ? 'Guarde a data' : 'Guarde a data da coleta' }
  return { pode: true, motivo: null }
}

/**
 * O que o leitor de tela ouve quando uma decisão volta guardada (o foco já pulou para o próximo campo e ele só
 * ouviria o rótulo dele): "Hemoglobina glicada: 5,1 % guardado. Falta 1 decisão."
 */
export function anuncioDaDecisao(item: ItemDaConferencia, decisao: Decisao, valorCorrigido: number | undefined, faltam: number): string {
  const nome = nomeCurto(item.nome)
  let frase: string
  const convertido = decisao === 'certo' ? valorConvertidoDe(item) : null
  if (decisao === 'nao_e_exame') frase = podeDigitar(item) ? `${nome}: não é exame, guardado.` : `${nome}: guardado sem gráfico.`
  else if (decisao === 'corrigido' && valorCorrigido !== undefined) frase = `${nome}: ${guardadoNaTela(item, valorCorrigido)} guardado.`
  else if (convertido !== null) frase = `${nome}: ${guardadoNaTela(item, convertido)} guardado.`
  else frase = `${nome}: guardado.`
  if (faltam === 0) return frase
  return `${frase} ${faltam === 1 ? 'Falta 1 decisão.' : `Faltam ${faltam} decisões.`}`
}

/** Ao lado de "Confirmar laudo" ligado: as páginas que a confirmação fecha. */
export function oQueOConfirmarFecha(paginas: number, telefone: boolean): string | null {
  if (paginas <= 1) return null
  return telefone ? `${paginas} páginas` : `As ${paginas} páginas de uma vez.`
}

/** O que entra no laudo confirmado: quantos valores em Exames e quais ficam guardados sem gráfico. */
export function oQueEntrou(conferencia: Conferencia): { emExames: number; semGrafico: string[] } {
  const itens = conferencia.paginas.flatMap((p) => [...p.emDuvida, ...p.semDuvida])
  const semGrafico = itens.filter((i) => !i.nomeReconhecido || i.decisao === 'nao_e_exame').map((i) => nomeCurto(i.nome))
  return { emExames: conferencia.valoresQueEntram, semGrafico }
}

/** Página inteira em dúvida (foto ruim): todo valor dela ficou em dúvida, e são muitos. */
export function paginaInteiraEmDuvida(conferencia: Conferencia): number | null {
  const pagina = conferencia.paginas.find((p) => p.semDuvida.length === 0 && p.emDuvida.length > 3)
  return pagina?.numero ?? null
}

/**
 * O laudo de uma criança nunca abre no endereço de outra: o back resolve a criança pelo documento e responderia, e a
 * tela mostraria o laudo com o nome errado no topo. Sem a criança no documento (back de hoje), a tela confia no back.
 */
export function ehDaCrianca(doc: Pick<Documento, 'childId'>, childId: string): boolean {
  return doc.childId === null || doc.childId === childId
}

/**
 * A médica pode mudar um valor do laudo que a família conferiu, antes de "Conferir também", só quando o documento diz
 * que pode (o back de hoje recusa a mudança depois da família).
 */
export function podeMudarDepoisDaFamilia(doc: Pick<Documento, 'podeMudarDepoisDaFamilia'>): boolean {
  return doc.podeMudarDepoisDaFamilia
}

/**
 * O Enter repetido (a tecla segurada): depois de guardar, o foco vai ao controle seguinte, e o mesmo Enter não pode
 * acioná-lo. Toda decisão pede um Enter novo.
 */
export function ehEnterRepetido(evento: Pick<KeyboardEvent, 'key' | 'repeat'>): boolean {
  return evento.key === 'Enter' && evento.repeat
}

/** O back não tem a rota de descartar (o da demonstração responde 404 ou 405): a tela diz isso no lugar. */
export function semRotaDeDescartar(erro: Pick<ErroDaApi, 'status'>): boolean {
  return erro.status === 404 || erro.status === 405
}

/** A nota de "Será guardado como", com o nome do exame em minúscula no meio da frase. */
export function nomeNaFrase(nome: string): string {
  return minusculaInicial(nomeCurto(nome))
}
