// As palavras de Exames, as da maquete (maquetes/40-exames.html). "gráfico", nunca "curva". Nada interpreta valor:
// a referência é o texto impresso no laudo, sem "alto", "baixo", "alterado" nem "normal".
import type { PontoDaSerie, QuemConferiu } from '../../api/modelos.ts'
import { dataCurta, numero, casasDe, plural } from '../../dominio/formatar.ts'

export const EXAMES = {
  titulo: 'Exames',
  comMaisDeUm: 'Exames com mais de um valor',
  comMaisDeUmApoio: (n: number) =>
    `${plural(n, 'exame', 'exames')}, em ordem alfabética, no mesmo tempo. Cada gráfico tem a escala do seu exame, pela regra do gráfico grande.`,
  comMaisDeUmTelefone: (n: number) => `${n} com mais de um valor, em ordem alfabética`,
  valores: (n: number, unidade: string | null) => (unidade ? `${plural(n, 'valor', 'valores')}, em ${unidade}` : plural(n, 'valor', 'valores')),
  ultimoValor: 'Último valor',
  ultimoValorLeitor: 'Último valor: ',
  coletaDoUltimo: 'Coleta do último valor: ',
  comUmSo: 'Com um valor só',
  comUmSoApoio: (n: number) => `${plural(n, 'exame', 'exames')}. O gráfico aparece quando chegar o segundo valor.`,
  comUmSoTelefone: (n: number) => `${n} com um valor só`,
  comUmSoTelefoneApoio: 'O gráfico aparece com o segundo valor',
  verOsDeUm: (n: number) => `Ver os ${n}`,
  verOsDeUmLeitor: (n: number) => `Ver os ${n} exames com um valor só`,
  esconderOsDeUm: 'Esconder',
  graficoPequeno: (nome: string, unidade: string | null, valores: string) =>
    `Gráfico de ${minusculaDoExame(nome)}${unidade ? `, em ${unidade}` : ''}: ${valores}`,
  buscando: 'Buscando os exames',
  hoje: (n: number) =>
    `${plural(n, 'exame', 'exames')}, em ordem alfabética, com o último valor de cada um. O nome abre o gráfico do exame.`,
  hojeLegenda: (n: number) => `${plural(n, 'exame', 'exames')}, com o último valor de cada um`,
  colunas: { exame: 'Exame', ultimo: 'Último valor', unidade: 'Unidade', coleta: 'Coleta' },
} as const

export const VAZIO = {
  apoio: 'Nenhum valor conferido ainda',
  titulo: 'Ainda não há exame conferido',
  texto: 'Cada valor conferido vira um ponto aqui; com dois valores do mesmo exame, ele ganha gráfico.',
  textoComputador: 'Laudo lido sem dúvida entra direto. Laudo com dúvida entra quando quem enviou confirmar o laudo, de uma vez.',
  textoTelefone: 'Para começar, toque em Enviar documento, aqui embaixo, e escolha o PDF do laudo.',
  formato: 'PDF do laudo, até 50 MB',
} as const

export const FALHA = {
  lista: 'Não deu para buscar os exames',
  grafico: 'Não deu para buscar o gráfico',
} as const

export const AVISO_DO_LAUDO = {
  /**
   * `deVoce`: o back diz que quem olha enviou (ou que só ela pode conferir o laudo que aguarda); sem isso, a frase não
   * afirma quem enviou nem quem confirma.
   */
  depois: (quando: string, deVoce: boolean) =>
    deVoce
      ? `, enviado ${quando} por você. Os valores dele aparecem aqui quando você confirmar o laudo.`
      : `, enviado ${quando}. Os valores dele aparecem aqui quando o laudo for confirmado.`,
  coleta: (data: string) => `, coleta em ${data}`,
  conferir: (n: number | null) => (n && n > 0 ? `Conferir ${plural(n, 'valor', 'valores')}` : 'Abrir o laudo'),
  outros: (n: number) => ` Mais ${plural(n, 'laudo ainda não confirmado', 'laudos ainda não confirmados')} na linha do tempo.`,
} as const

export const GRAFICO = {
  todos: 'Todos os exames',
  voltar: 'Voltar para todos os exames',
  /** O fim do resumo que aparece ao passar o mouse num ponto (ou ao chegar nele pelo teclado). */
  verMaisComOMouse: 'Clique para ver mais',
  verMaisComOTeclado: 'Enter para ver mais',
  meta: (unidade: string | null, pontos: readonly PontoDaSerie[]) => {
    const primeiro = pontos[0]
    const ultimo = pontos[pontos.length - 1]
    const em = unidade ? `Em ${unidade}. ` : ''
    if (!primeiro || !ultimo) return em.trim()
    if (pontos.length === 1) return `${em}1 valor, em ${dataCurta(primeiro.dataColeta)}.`
    return `${em}${pontos.length} valores, de ${dataCurta(primeiro.dataColeta)} a ${dataCurta(ultimo.dataColeta)}.`
  },
  escala: (de: string, ate: string, unidade: string | null) =>
    `Escala: o eixo vai de um quarto abaixo do menor valor a um quarto acima do maior (aqui, de ${de} a ${ate}${unidade ? ` ${unidade}` : ''}), em todo exame. Não começa em zero, então diferenças pequenas parecem maiores do que são: leia os números escritos.`,
  escalaTelefone: (de: string, ate: string, unidade: string | null) =>
    `O eixo vai de um quarto abaixo do menor valor a um quarto acima do maior (${de} a ${ate}${unidade ? ` ${unidade}` : ''}). Não começa em zero: leia os números.`,
  nome: (nome: string, unidade: string | null) =>
    `Gráfico de ${minusculaDoExame(nome)}${unidade ? `, em ${unidade}` : ''}. Os mesmos valores estão na tabela.`,
  descricao: 'Cada ponto é um valor conferido e abre a data, o laboratório e a referência impressa no laudo.',
  tabela: (n: number) => (n === 1 ? 'O valor, em tabela' : `Os ${n} valores, em tabela`),
  tabelaTelefone: (n: number) => (n === 1 ? 'O valor' : `Os ${n} valores`),
  toqueNumaLinha: 'Toque numa linha para abrir',
  colunas: {
    data: 'Data da coleta',
    valor: (unidade: string | null) => (unidade ? `Valor, em ${unidade}` : 'Valor'),
    laboratorio: 'Laboratório',
    referencia: 'Referência impressa no laudo',
    enviadoPor: 'Enviado por',
    laudo: 'Laudo',
  },
  verOLaudo: 'Ver o laudo',
  /**
   * No lugar de "Ver o laudo", quando quem olha não pode abrir a página. A tela não afirma regra de acesso (quem
   * abre depende do perfil e do back, e pedir liberação à família nem sempre adianta), e não diz nada do laudo.
   */
  laudoNaoAbre: 'A página deste laudo não abre para a sua conta.',
  laudoNaoAbreNaTabela: 'Não abre para a sua conta',
  baixarOLaudo: 'Baixar o laudo',
  verOLaudoDe: (data: string) => `Ver o laudo de ${data}`,
  baixarOLaudoDe: (data: string) => `Baixar o laudo de ${data}`,
  abrirOValor: 'Abrir o valor de',
  fecharOValor: (data: string) => `Fechar o valor de ${data}`,
  referenciaNoLaudo: (referencia: string | null) =>
    referencia ? `Referência impressa neste laudo: ${referencia}` : 'Sem referência impressa neste laudo.',
  semReferencia: 'Sem referência impressa',
  referencias: 'Referência impressa em cada laudo',
  /** As datas dos laudos de um grupo. Data repetida (dois laudos do mesmo dia) sai uma vez, com a contagem na frente. */
  laudosDe: (datas: readonly string[]) => {
    const unicas = [...new Set(datas)]
    if (datas.length === 1) return `Laudo de ${datas[0]}`
    const lista = unicas.length === 1 ? unicas[0] : `${unicas.slice(0, -1).join(', ')} e ${unicas[unicas.length - 1]}`
    if (unicas.length === datas.length) return `Laudos de ${lista}`
    return unicas.length === 1 ? `${datas.length} laudos de ${lista}` : `${datas.length} laudos, de ${lista}`
  },
  referenciasNota: (unidade: string | null) =>
    `Cada uma como o laudo imprimiu.${unidade ? ` Os valores do gráfico estão em ${unidade}.` : ''} A tela não escolhe uma delas, e o gráfico não desenha nenhuma.`,
} as const

/** "Hemoglobina glicada (HbA1c)" vira "hemoglobina glicada (HbA1c)" no meio da frase; sigla fica como está. */
function minusculaDoExame(nome: string): string {
  const primeira = nome.split(/\s+/)[0] ?? ''
  if (primeira.length > 1 && primeira === primeira.toUpperCase()) return nome
  return nome.charAt(0).toLowerCase() + nome.slice(1)
}

/** O nome curto do laboratório, embaixo da data no gráfico: "Laboratório Quelvara", "Lumeral". */
export function laboratorioCurto(nome: string | null): string | null {
  if (!nome) return null
  const palavras = nome.trim().split(/\s+/)
  if (palavras.length <= 2) return nome.trim()
  return /^laborat[oó]rio$/i.test(palavras[0] ?? '') ? palavras.slice(0, 2).join(' ') : (palavras[0] ?? nome)
}

/** O número como está no exame: a vírgula e as casas do catálogo; sem catálogo, as do próprio valor. */
export function valorDoExame(valor: number, casas: number | null): string {
  return numero(valor, casas ?? casasDe(valor))
}

/** Uma ponta da escala ("3,75"): as casas do exame e até duas a mais, sem zero sobrando. */
export function pontaDaEscala(valor: number, casas: number | null): string {
  const minimo = casas ?? 0
  return valor.toLocaleString('pt-BR', { minimumFractionDigits: minimo, maximumFractionDigits: minimo + 2 })
}

function nomeDeQuemConferiu(c: QuemConferiu): string {
  if (c.ehVoce) return 'você'
  return c.nome ?? 'um profissional de saúde'
}

/** Quem enviou, para a coluna "Enviado por": "Você", "Família" ou o nome do profissional. */
export function enviadoPorCurto(ponto: PontoDaSerie): string {
  const quem = ponto.enviadoPor
  if (quem.ehVoce) return 'Você'
  if (ponto.origem === 'familia' || quem.grupo === 'familia') return 'Família'
  return quem.nome ?? 'Profissional de saúde'
}

/**
 * A linha de baixo da coluna "Enviado por", só no laudo da família: se o médico já conferiu. Só o que o back diz:
 * sem a lista de conferências (`semConferenciaDoMedico` nulo), não diz nada sobre o médico.
 */
export function notaDoEnvio(ponto: PontoDaSerie): string | null {
  if (ponto.origem !== 'familia') return null
  if (ponto.semConferenciaDoMedico === true) return 'ainda sem conferência do médico'
  // Falso: o back diz que um profissional conferiu, e quem foi vem na lista; sem ele na lista, nada se afirma.
  const medico = ponto.semConferenciaDoMedico === false ? ponto.conferidoPor.find((c) => c.grupo === 'saude') : undefined
  return medico ? `conferido também por ${nomeDeQuemConferiu(medico)}` : null
}

/**
 * A frase de quem enviou, no balão e na folha do valor. `confereTambem`: quem olha é o médico que confere o laudo
 * da família ("No laudo, você confere também.").
 */
export function quemEnviouFrase(ponto: PontoDaSerie, confereTambem: boolean): string {
  const nota = notaDoEnvio(ponto)
  const comNota = nota ? `, ${nota}` : ''
  if (ponto.enviadoPor.ehVoce) return `Enviado por você${comNota}.`
  if (ponto.origem === 'familia' || ponto.enviadoPor.grupo === 'familia') {
    const confere = confereTambem && ponto.semConferenciaDoMedico === true ? ' No laudo, você confere também.' : ''
    return `Enviado pela família${comNota}.${confere}`
  }
  return `Enviado por ${ponto.enviadoPor.nome ?? 'um profissional de saúde'}.`
}

/** O que o leitor de tela ouve no ponto do gráfico. */
export function rotuloDoPonto(ponto: PontoDaSerie, valor: string, unidade: string | null): string {
  const lab = laboratorioCurto(ponto.laboratorio)
  const quem = quemEnviouFrase(ponto, false).replace(/\.$/, '')
  return `${valor}${unidade ? ` ${unidade}` : ''}, coleta em ${dataCurta(ponto.dataColeta)}${lab ? `, ${lab}` : ''}, ${quem.charAt(0).toLowerCase()}${quem.slice(1)}. Abrir este valor`
}
