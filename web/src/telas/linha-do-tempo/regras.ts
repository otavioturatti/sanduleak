// As regras da linha do tempo (maquetes/30-linha-do-tempo.html), puras, para a tela e os testes:
// quem olha, o registro da vez, a linha do que espera, os anos, o filtro da constelação e o texto de cada registro.
// Nada aqui interpreta valor de exame: a linha do tempo não mostra valor nenhum.
import type { Documento, Grupo, QuemConferiu, Registro, SeloDoRegistro } from '../../api/modelos.ts'
import { dataCurta, isoLocal, laboratorioCurto, paraData } from '../../dominio/formatar.ts'
import type { PerfilNaCrianca } from '../../moldura/Sessao.tsx'

const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

// ---------------------------------------------------------------------------------------------
// Quem olha
// ---------------------------------------------------------------------------------------------

/** O que muda na tela conforme quem olha: a família, o nível essencial (só o que enviou) e o resto da saúde. */
export interface Olhar {
  /** Responsável: escreve o cartão, lê as observações da escola, baixa a linha do tempo. */
  familia: boolean
  /** Nível essencial: só o que enviou, sem nomes, sem Exames, com os avisos. */
  essencial: boolean
  /** O dia de hoje (AAAA-MM-DD), para "enviado hoje". */
  hoje: string
}

export function olharDe(perfil: PerfilNaCrianca | null, hoje: string): Olhar {
  return {
    familia: perfil?.papel === 'responsavel',
    essencial: perfil?.papel === 'profissional' && perfil.nivel === 'essencial',
    hoje,
  }
}

// ---------------------------------------------------------------------------------------------
// Datas
// ---------------------------------------------------------------------------------------------

/** O dia (AAAA-MM-DD, no fuso do aparelho) de um instante. */
export function diaDe(instante: string): string {
  return isoLocal(new Date(instante))
}

/** "2025-09-05" vira { dia: "05 set", ano: "2025" }: a data ao lado do fio. */
export function dataNoFio(iso: string): { dia: string; ano: string } {
  const d = paraData(iso)
  return { dia: `${String(d.getDate()).padStart(2, '0')} ${MESES[d.getMonth()] ?? ''}`, ano: String(d.getFullYear()) }
}

/** "14h20", "7h05": a hora como se fala (a mesma da escola, "Observação guardada às 7h52."). */
export function horaDe(instante: string): string {
  const d = new Date(instante)
  return `${d.getHours()}h${String(d.getMinutes()).padStart(2, '0')}`
}

/** "hoje, 27/11/2026," ou "em 20/11/2026": o dia em que o registro entrou, na meta. */
function quandoEntrou(registro: Registro, olhar: Olhar): { hoje: boolean; data: string } {
  const dia = diaDe(registro.enviadoEm)
  return { hoje: dia === olhar.hoje, data: dataCurta(dia) }
}

// ---------------------------------------------------------------------------------------------
// O registro da vez e a linha do que espera
// ---------------------------------------------------------------------------------------------

/**
 * O laudo é de quem olha: o back diz que foi ela que enviou, ou que ela pode conferir o laudo que aguarda (o
 * `podeConferir` do back da dev, que só quem enviou tem), mesmo sem dizer se a leitura terminou.
 */
function deQuemOlha(registro: Registro): boolean {
  return registro.enviadoPor.ehVoce || registro.podeEsperarPorVoce
}

/** O registro sem leitura que quem olha enviou: espera o registro à mão dela. */
function esperaORegistroAMao(registro: Registro): boolean {
  return registro.situacao === 'sem_leitura' && registro.enviadoPor.ehVoce
}

/**
 * Back de hoje: o item aguardando não diz de quem é, e "conferir" vale por tentativa para quem tem a ação
 * (maquete, hoje-c). Ao abrir, a tela do laudo diz se quem olha pode conferir. No back corrigido não acontece.
 */
export function conferePorTentativa(registro: Registro): boolean {
  return registro.situacao === 'aguardando' && registro.podeConferir && !registro.esperaPorVoce
}

/**
 * O registro espera quem olha, e quem olha pode resolver: conferir o que enviou, conferir também o laudo que a
 * família conferiu, registrar à mão o que o leitor não leu. Cada pedido vale só na situação em que faz sentido: o back
 * calcula "pode conferir" sem olhar o estado do documento, e um laudo conferido não pede conferência de novo.
 * O recusado nunca espera ninguém: é estado final, não se descarta, e quem enviou só pode mandar outro arquivo.
 */
export function esperaQuemOlha(registro: Registro): boolean {
  return esperaConferencia(registro) || esperaORegistroAMao(registro)
}

/** O laudo espera a conferência de quem olha: o que enviou e ainda não conferiu, ou o da família, para conferir também. */
function esperaConferencia(registro: Registro): boolean {
  if (registro.situacao === 'aguardando') return registro.esperaPorVoce
  if (registro.situacao === 'conferido') return registro.podeConferirTambem
  return false
}

/**
 * O registro da vez: o único ponto aceso e o único botão principal. É o primeiro da lista que espera quem olha
 * (ou que, no back de hoje, talvez espere: "por tentativa"). O recusado fica no lugar dele no fio, com o selo e
 * "Enviar outro arquivo" ao lado, sem tomar o ponto aceso: senão uma recusa antiga ocuparia o alto para sempre.
 */
export function registroDaVez(registros: readonly Registro[]): Registro | null {
  return registros.find((r) => esperaQuemOlha(r) || conferePorTentativa(r)) ?? null
}

export interface LinkDaEspera {
  documentId: string
  texto: string
}

export interface FraseDaEspera {
  /** "2 laudos esperam você conferir", "1 laudo seu ainda não foi confirmado": também o aviso do topo encolhido. */
  titulo: string
  /** O aviso do topo encolhido no telefone, que divide a linha com "Conta": "2 laudos esperam você". */
  curto: string
  links: LinkDaEspera[]
}

function plural(n: number, um: string, varios: string): string {
  return n === 1 ? um : varios
}

/**
 * O laudo de quem olha talvez espere a conferência: está aguardando, quem olha pode conferir, e o back não diz se a
 * leitura terminou (os dois backs vivos não dizem). Não se afirma que ele espera você conferir; diz-se o que é
 * verdade nos dois casos: ainda não foi confirmado.
 */
function talvezEspere(registro: Registro): boolean {
  return registro.situacao === 'aguardando' && !registro.esperaPorVoce && registro.podeEsperarPorVoce
}

/** O registro conta na linha do alto: espera quem olha, ou talvez espere (sem saber se a leitura terminou). */
export function contaNaEspera(registro: Registro): boolean {
  return esperaConferencia(registro) || talvezEspere(registro)
}

/**
 * A linha no alto da lista: quantos laudos esperam quem olha e um link para cada um. A lista segue a data do
 * documento, e o laudo que entrou hoje pode cair no meio dela; a linha leva a cada um. Só conta o que quem olha pode
 * resolver agora: o recusado e o laudo já conferido (sem "conferir também") ficam fora, venha o que vier do back.
 * Com algum laudo que talvez ainda esteja em leitura, a frase não diz "espera você conferir": diz que não foi confirmado.
 */
export function fraseDaEspera(registros: readonly Registro[], olhar: Olhar): FraseDaEspera | null {
  const esperam = registros.filter(contaNaEspera)
  const n = esperam.length
  if (n === 0) return null
  const semCerteza = esperam.some(talvezEspere)
  const todosDaFamilia = !semCerteza && esperam.every((r) => r.podeConferirTambem)
  const titulo = semCerteza
    ? `${n} ${plural(n, 'laudo seu ainda não foi confirmado', 'laudos seus ainda não foram confirmados')}`
    : todosDaFamilia
      ? `${n} ${plural(n, 'laudo da família espera', 'laudos da família esperam')} você conferir também`
      : `${n} ${plural(n, 'laudo espera', 'laudos esperam')} você conferir`
  const curto = semCerteza
    ? `${n} ${plural(n, 'laudo seu a confirmar', 'laudos seus a confirmar')}`
    : `${n} ${plural(n, 'laudo espera', 'laudos esperam')} você`
  const links = esperam.map((r): LinkDaEspera => {
    const { hoje, data } = quandoEntrou(r, olhar)
    const doDocumento = dataCurta(r.dataNoFio)
    let texto: string
    if (r.enviadoPor.ehVoce) texto = hoje ? 'o que você enviou hoje' : `o que você enviou em ${data}`
    else if (todosDaFamilia) texto = hoje ? 'o enviado hoje' : `o de ${doDocumento}`
    else if (r.podeConferirTambem || r.origem === 'familia') texto = `um da família, de ${doDocumento}`
    else texto = `o de ${doDocumento}`
    return { documentId: r.documentId, texto }
  })
  return { titulo, curto, links }
}

// ---------------------------------------------------------------------------------------------
// Anos e filtro
// ---------------------------------------------------------------------------------------------

export interface GrupoDoAno {
  ano: string
  registros: Registro[]
}

/** Os registros em sequência, juntos por ano do dia em que ficam no fio, na ordem em que chegaram. */
export function agruparPorAno(registros: readonly Registro[]): GrupoDoAno[] {
  const grupos: GrupoDoAno[] = []
  for (const r of registros) {
    const ano = r.dataNoFio.slice(0, 4)
    const ultimo = grupos[grupos.length - 1]
    if (ultimo && ultimo.ano === ano) ultimo.registros.push(r)
    else grupos.push({ ano, registros: [r] })
  }
  return grupos
}

/** Acima disto (ou com mais para pedir) o fio ganha os separadores de ano e a barra que pula para cada um. */
export const LIMITE_DO_HISTORICO_CURTO = 8

export function historicoLongo(quantos: number, temMais: boolean): boolean {
  return temMais || quantos > LIMITE_DO_HISTORICO_CURTO
}

/** De que estrela veio o registro: quem enviou, ou o lado do documento. */
export function grupoDoRegistro(registro: Registro): Grupo | null {
  if (registro.enviadoPor.grupo) return registro.enviadoPor.grupo
  if (registro.origem === 'familia') return 'familia'
  if (registro.origem === 'profissional') return 'saude'
  return null
}

/** A constelação filtra pela origem de cada registro já carregado (a rota não filtra por grupo). */
export function filtrar(registros: readonly Registro[], grupo: Grupo | null): Registro[] {
  if (grupo === null) return [...registros]
  return registros.filter((r) => grupoDoRegistro(r) === grupo)
}

/** A constelação só filtra quando o back diz a origem dos registros, e nunca para o nível essencial. */
export function constelacaoFiltra(registros: readonly Registro[], olhar: Olhar): boolean {
  return !olhar.essencial && registros.some((r) => grupoDoRegistro(r) !== null)
}

const QUEM_DO_GRUPO: Record<Grupo, string> = { familia: 'a família', saude: 'a saúde', escola: 'a escola' }

/** A frase ao lado de "Linha do tempo". */
export function textoDoCabecalho(p: {
  total: number
  filtrados: number
  grupo: Grupo | null
  temMais: boolean
  ordenada: boolean
  olhar: Olhar
}): string {
  const { total, filtrados, grupo, temMais, ordenada, olhar } = p
  if (grupo !== null) {
    const quem = QUEM_DO_GRUPO[grupo]
    return temMais
      ? `Só o que ${quem} enviou, entre os ${total} registros já carregados`
      : `Só o que ${quem} enviou: ${filtrados} de ${total} ${plural(total, 'registro', 'registros')}`
  }
  if (total === 0) return olhar.essencial ? 'Nenhum registro enviado por você ainda' : 'Nenhum registro ainda'
  if (olhar.essencial) return `${total} ${plural(total, 'registro, enviado', 'registros, enviados')} por você`
  const ordem = ordenada ? 'pela data do documento' : 'do último que entrou ao primeiro'
  if (temMais) return `Os ${total} mais recentes, ${ordem}`
  return `${total} ${plural(total, 'registro', 'registros')}, ${ordem}`
}

// ---------------------------------------------------------------------------------------------
// O texto de cada registro
// ---------------------------------------------------------------------------------------------

/** Um pedaço da meta: texto, o selo de quem enviou ("verificado", "não verificado") ou a quebra de linha. */
export type PedacoDaMeta = string | { selo: 'verificado' | 'naoVerificado' } | { quebra: true }

/**
 * Os selos que a linha mostra (os de "verificado" e "sem conferência do médico" vão em texto, na meta). O laudo que a
 * família enviou e conferiu leva "Enviado pela família" e "Conferido" para todo mundo, a própria família inclusive:
 * o selo só espera o médico quando foi o médico que enviou (decisão do Arthur, rodada 3, 28/11/2026).
 */
export function selosNaLinha(registro: Registro): (SeloDoRegistro | 'lendo')[] {
  const daFamilia = registro.origem === 'familia'
  switch (registro.situacao) {
    case 'recusado':
      return ['recusado']
    case 'lendo':
      return ['lendo']
    case 'aguardando':
      return daFamilia ? ['aguardando_confirmacao', 'enviado_pela_familia'] : ['aguardando_confirmacao']
    case 'conferido':
      return daFamilia ? ['enviado_pela_familia', 'conferido'] : ['conferido']
    case 'manual':
      return ['registrado_a_mao']
    case 'sem_leitura':
      return ['sem_leitura']
    case 'nao_confirmado':
      return ['nao_confirmado']
  }
}

/**
 * "você", "Dra. Iolanda Ferraz Quintal", "um profissional e você": quem da saúde conferiu o laudo da família, ou nulo.
 * Só vale com `semConferenciaDoMedico` falso (o back diz que alguém da saúde conferiu, e a lista diz quem); sem
 * ninguém da saúde na lista, a tela não afirma que alguém conferiu.
 */
function quemConferiuDaSaude(registro: Registro): string | null {
  if (registro.semConferenciaDoMedico !== false) return null
  const nomes = registro.conferidoPor
    .filter((c: QuemConferiu) => c.grupo === 'saude')
    .map((c) => (c.ehVoce ? 'você' : (c.nome ?? 'um profissional')))
  if (nomes.length <= 1) return nomes[0] ?? null
  return `${nomes.slice(0, -1).join(', ')} e ${nomes[nomes.length - 1] ?? ''}`
}

/** "Enviado por Taíssa Moreira Valente, não verificado, em 09/09/2025", "Enviado pela família em ...". */
function enviadoPor(registro: Registro, data: string): PedacoDaMeta[] {
  const quem = registro.enviadoPor
  if (quem.ehVoce) return [`Enviado por você em ${data}`]
  if (quem.grupo === 'familia' || registro.origem === 'familia') return [`Enviado pela família em ${data}`]
  if (quem.nome) {
    return [`Enviado por ${quem.nome}, `, { selo: quem.verificado ? 'verificado' : 'naoVerificado' }, `, em ${data}`]
  }
  // Back de hoje: sem nome nem lado, só se sabe se quem enviou tem selo (maquete, hoje-c). A data já está no fio.
  if (quem.id !== null) {
    if (registro.tipo === 'manual' && registro.dataDoDocumento) {
      return [`Data do documento: ${dataCurta(registro.dataDoDocumento)}, informada por quem registrou.`]
    }
    return quem.verificado ? ['Quem enviou tem selo ', { selo: 'verificado' }, '.'] : ['Quem enviou não tem selo de profissional.']
  }
  return [`Enviado em ${data}`]
}

/**
 * A linha de quem enviou e de onde o registro está, para a folha de cada registro. `comLado`: no computador há
 * um botão ao lado ("Conferir também"); a segunda frase desce para a linha de baixo.
 */
export function metaDoRegistro(registro: Registro, olhar: Olhar): PedacoDaMeta[] {
  const { data } = quandoEntrou(registro, olhar)
  const base = enviadoPor(registro, data)
  switch (registro.situacao) {
    case 'conferido': {
      if (registro.origem !== 'familia') return base
      // true: o back diz que nenhum profissional conferiu; false: diz que algum conferiu (e a lista diz quem). null:
      // o back não diz quem conferiu (a lista de conferências não veio), e a tela não afirma nada sobre isso.
      if (registro.semConferenciaDoMedico === true) return [...base, ',', { quebra: true }, 'ainda sem conferência do médico.']
      const daSaude = quemConferiuDaSaude(registro)
      return daSaude ? [...base, `. Conferido pela família e por ${daSaude}.`] : base
    }
    case 'manual':
      return base
    case 'nao_confirmado':
      return [`Enviado em ${data}. Quem enviou perdeu o acesso antes de conferir.`]
    case 'aguardando': {
      if (registro.esperaPorVoce || deQuemOlha(registro)) {
        const n = registro.valoresAConferir
        if (n !== null && n > 0) return [...base, `. ${n} ${plural(n, 'valor espera', 'valores esperam')} você conferir.`]
        // Sem a contagem, o back de hoje não diz se a leitura já terminou: a tela não pede o que talvez não dê.
        if (n === null) return [...base, '. Ainda não conferido.']
        return [...base, '. Falta você confirmar o laudo.']
      }
      // Laudo de outra pessoa que ainda não conferiu: o back não diz quem enviou.
      return [`Enviado em ${data}. Ainda sem conferência de quem enviou.`]
    }
    case 'lendo':
      return [...base, '. O leitor está lendo.']
    case 'sem_leitura':
      return registro.enviadoPor.ehVoce ? [...base, '. O leitor não leu: falta informar a data e o tipo.'] : base
    case 'recusado':
      return [...base, '. Só você vê este registro.']
  }
}

/**
 * A meta do registro da vez (a folha grande): "Enviado hoje, 27/11/2026, por você." `curta`: a do telefone, que
 * cabe numa linha ao lado da miniatura ("Enviado hoje por você").
 */
export function metaDoRegistroDaVez(registro: Registro, olhar: Olhar, curta = false): string {
  const { hoje, data } = quandoEntrou(registro, olhar)
  // Por tentativa e de quem olha (o back diz o dono, não se a leitura terminou): a meta comum, com "por você".
  if (conferePorTentativa(registro) && !deQuemOlha(registro)) {
    return 'Ainda ninguém confirmou. Daqui não dá para saber quem enviou nem quantos valores ficaram em dúvida: ao abrir, a tela diz se você pode conferir.'
  }
  if (registro.podeConferirTambem) {
    // Só se afirma que nenhum médico conferiu quando o back diz (a lista de conferências veio).
    const semMedico = registro.semConferenciaDoMedico === true ? ', ainda sem conferência do médico' : ''
    return hoje ? `Enviado hoje, ${data}, pela família${semMedico}.` : `Enviado pela família em ${data}${semMedico}.`
  }
  if (curta) return hoje ? 'Enviado hoje por você' : `Enviado em ${data} por você`
  return hoje ? `Enviado hoje, ${data}, por você.` : `Enviado em ${data} por você.`
}

/** Sem saber se a leitura terminou nem quantos valores faltam: a tela do laudo diz ao abrir. */
const AO_ABRIR = 'Ao abrir, você vê se a leitura terminou e o que falta conferir.'

/** O que o registro da vez pede, ao lado do selo ("O leitor deixou 2 valores para você conferir."). */
export function situacaoDoRegistroDaVez(registro: Registro): string {
  if (conferePorTentativa(registro)) return deQuemOlha(registro) ? AO_ABRIR : ''
  if (registro.podeConferirTambem) return 'A família já conferiu. Veja o papel e os valores.'
  if (registro.situacao === 'sem_leitura') return 'O leitor não leu este documento. Informe a data e o tipo.'
  const n = registro.valoresAConferir
  if (n === null) return AO_ABRIR
  if (n === 0) return 'Falta você confirmar o laudo.'
  const valores = `${n} ${plural(n, 'valor', 'valores')}`
  return registro.origem === 'familia' ? `${valores} para você conferir.` : `O leitor deixou ${valores} para você conferir.`
}

/** O rótulo da ação do registro que espera quem olha (o botão principal, quando é o registro da vez). */
export function acaoDoRegistroDaVez(registro: Registro): string {
  if (registro.situacao === 'recusado') return 'Enviar outro arquivo'
  if (registro.podeConferirTambem) return 'Conferir também'
  if (registro.situacao === 'sem_leitura') return 'Registrar à mão'
  if (conferePorTentativa(registro)) return 'Abrir para conferir'
  return rotuloDeConferir(registro.valoresAConferir)
}

/**
 * "Conferir 2 valores", "Conferir o laudo" (lido, sem nada em dúvida) ou "Abrir o laudo" (o back de hoje não diz
 * quantos valores faltam nem se a leitura terminou: a tela do laudo diz ao abrir).
 */
function rotuloDeConferir(n: number | null): string {
  if (n === null) return 'Abrir o laudo'
  if (n === 0) return 'Conferir o laudo'
  return `Conferir ${n} ${plural(n, 'valor', 'valores')}`
}

/** "O PDF que você enviou hoje não entrou." */
export function tituloDoRecusado(registro: Registro, olhar: Olhar): string {
  const { hoje, data } = quandoEntrou(registro, olhar)
  return hoje ? 'O PDF que você enviou hoje não entrou' : `O PDF que você enviou em ${data} não entrou`
}

/** O ponto mostra a miniatura só de laudo que quem olha pode abrir; registro à mão e recusado ficam só com o ponto. */
export function mostraMiniatura(registro: Registro): boolean {
  return registro.tipo !== 'manual' && registro.situacao !== 'recusado' && registro.podeAbrir && registro.miniatura !== null
}

/**
 * Para onde o título leva: quem enviou e ainda tem o que fazer volta à tela do envio (que continua depois dele e
 * mostra a recusa); o laudo que espera a conferência de quem olha abre na tela de conferir; o resto abre o registro.
 * "Pode conferir" só conta enquanto o laudo aguarda: o back manda verdadeiro também no laudo já conferido.
 */
export function destinoDoRegistro(registro: Registro, childId: string): string {
  const s = registro.situacao
  const continuaOEnvio =
    registro.enviadoPor.ehVoce &&
    (s === 'lendo' || s === 'sem_leitura' || s === 'recusado' || (s === 'aguardando' && registro.podeConferir))
  if (continuaOEnvio || esperaConferencia(registro) || conferePorTentativa(registro)) return `/c/${childId}/laudo/${registro.documentId}`
  return `/c/${childId}/registro/${registro.documentId}`
}

/** O que o registro aberto precisa do documento para saber o que pedir. */
export type DocumentoDoRegistro = Pick<Documento, 'status' | 'podeConferir' | 'podeConferirTambem' | 'enviadoPorVoce'>

/**
 * O que o registro aberto pede de quem olha, ou nulo. Quem manda é a situação do documento, que a tela acabou de
 * buscar: ela diz se a leitura terminou, coisa que o item da linha do tempo do back de hoje não diz. Laudo ainda em
 * leitura não pede conferência; laudo conferido só pede "Conferir também" a quem pode.
 */
export function acaoDoRegistroAberto(registro: Registro | null, doc: DocumentoDoRegistro): string | null {
  switch (doc.status) {
    case 'aguardando_conferencia': {
      if (!(registro?.esperaPorVoce || doc.podeConferir)) return null
      // Sem saber de quem é o laudo (back sem as bandeiras), a ação é tentar: ao abrir, a tela diz se dá.
      if (registro && conferePorTentativa(registro) && !deQuemOlha(registro) && !doc.enviadoPorVoce) return 'Abrir para conferir'
      // A leitura terminou (o documento diz): sem a contagem, é o laudo inteiro que espera.
      return rotuloDeConferir(registro?.valoresAConferir ?? 0)
    }
    case 'conferido':
      return registro?.podeConferirTambem || doc.podeConferirTambem ? 'Conferir também' : null
    case 'sem_leitura_automatica':
      return registro?.enviadoPor.ehVoce || doc.enviadoPorVoce ? 'Registrar à mão' : null
    default:
      return null
  }
}

/** Quem conferiu, no passo "Entrou na linha do tempo" do registro aberto. Sobre o médico, só o que o back diz. */
export function quemConferiuNoRegistro(registro: Registro): string {
  if (registro.origem === 'familia') {
    if (registro.semConferenciaDoMedico === true) return 'conferido pela família, ainda sem conferência do médico'
    const daSaude = quemConferiuDaSaude(registro)
    return daSaude ? `conferido pela família e por ${daSaude}` : 'conferido pela família'
  }
  if (registro.enviadoPor.ehVoce) return 'conferido por você'
  return registro.enviadoPor.nome ? `conferido por ${registro.enviadoPor.nome}` : 'conferido por quem enviou'
}

/** O que a tela de escrever o cartão deixa na volta à linha do tempo: o instante em que guardou. */
export interface CartaoGuardado {
  cartaoGuardado: string
}

/** O instante do cartão guardado, se a volta trouxe (o estado da navegação é de quem navegou: lido com cuidado). */
export function lerCartaoGuardado(estado: unknown): string | null {
  if (typeof estado !== 'object' || estado === null || !('cartaoGuardado' in estado)) return null
  const em = estado.cartaoGuardado
  return typeof em === 'string' && Number.isFinite(Date.parse(em)) ? em : null
}

/**
 * Onde o cursor fica ao abrir o cartão para escrever: no fim da primeira linha do modelo que ainda está só com o
 * título ("Comunicação: "), ou no fim do texto.
 */
export function cursorAoAbrir(texto: string): number {
  let inicio = 0
  for (const linha of texto.split('\n')) {
    if (/:\s*$/.test(linha)) return inicio + linha.length
    inicio += linha.length + 1
  }
  return texto.length
}

/** O nome curto do documento para o topo do telefone ("Laudo Lumeral", "Relatório de fonoaudiologia"). */
export function tituloCurto(titulo: string, laboratorio: string | null): string {
  return laboratorio ? `Laudo ${laboratorioCurto(laboratorio)}` : titulo
}
