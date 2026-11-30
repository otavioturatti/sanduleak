// Modelos de tela: o que as telas recebem dos ganchos de src/api/consultas.ts.
// São montados pelos adaptadores (src/api/adaptadores/) a partir do contrato (contrato/esquemas.ts), contando com o
// back corrigido (maquetes/revisao/rodada-2.md). Quando um campo não vem (o back da dev, d4f1cdb, ainda não tem as
// lacunas; o da demonstração, origin/arthur-correcoes-back, não tem nem os campos de d4f1cdb), o adaptador preenche
// com o caminho de reserva: ninguém é "você", nada de miniatura, a ordem é a de entrada, e assim por diante. O que o
// back não disse fica nulo: o modelo não afirma o que a resposta não trouxe.
// Quando o back mudar o nome de um campo, mudam o contrato, o servidor falso e os adaptadores; estes tipos não.
//
// Datas: "AAAA-MM-DD" para dia (coleta, nascimento, data informada); instante ISO 8601 para o que tem hora.
// Códigos (situação, recusa, motivo) são códigos do back: o texto que a pessoa lê mora em src/textos.
// Nenhum modelo interpreta valor de exame: referência é o texto impresso, sem faixa, sem "alto" nem "baixo".
import type {
  Decisao,
  EstadoDaPagina,
  Nivel,
  Perfil,
  StatusDoDocumento,
  TipoDeConta,
  Vinculo,
} from '../../contrato/codigos.ts'
import type { Documento as DocumentoDoContrato } from '../../contrato/esquemas.ts'

// ---------------------------------------------------------------------------------------------
// Quem usa, as crianças e quem cuida
// ---------------------------------------------------------------------------------------------

/** As três estrelas da constelação: família, saúde e escola. */
export type Grupo = 'familia' | 'saude' | 'escola'

/** Estado de cada estrela: a de quem usa acende; a de um grupo com alguém ativo fica presente; sem ninguém, apagada. */
export type EstadoDaEstrela = 'acesa' | 'presente' | 'apagada'

/** Quem está usando (GET /me). */
export interface Eu {
  /** Nulo no back sem "quem sou eu" (o da demonstração): aí nenhum registro é "por você". */
  id: string | null
  /** Nome da conta. Nulo para família e visitante, que entram sem nome. */
  nome: string | null
  /** Nulo no back sem "quem sou eu": a tela não sabe o tipo da conta. */
  tipoDeConta: TipoDeConta | null
  /** Selo do time válido (conselho conferido). */
  verificado: boolean
}

/** O que quem usa pode fazer numa criança, pela matriz do back (contrato/matriz.ts). A tela não chama o que não pode. */
export interface OQuePosso {
  verLinhaDoTempo: boolean
  verExames: boolean
  enviarDocumento: boolean
  editarSobre: boolean
  /** A rota da escola: a escola e a família (que lê ali as observações). */
  verEscola: boolean
  escreverObservacao: boolean
  lerAvisos: boolean
  baixarLinhaDoTempo: boolean
}

/** Uma criança da lista "Escolha a criança" (GET /me/children). */
export interface CriancaDaLista {
  id: string
  nome: string
  /** Nulo enquanto o vínculo da família espera o time. */
  perfil: Perfil | null
  nivel: Nivel | null
  vinculo: Vinculo | null
  /** AAAA-MM-DD. Nulo no back que não manda a data de nascimento (o da demonstração). */
  nascimento: string | null
  /** Quantos laudos esperam a conferência de quem usa. Nulo quando o back não diz (LACUNA nos dois backs vivos). */
  laudosAConferir: number | null
  /** A estrela de quem usa nesta criança. Nula sem acesso ativo (vínculo pendente ou recusado). */
  meuGrupo: Grupo | null
  pode: OQuePosso
}

/** Uma pessoa da constelação (GET /children/{id}/people). */
export interface Pessoa {
  id: string
  /** Nulo para família e visitante, e sempre que quem usa não tem direito a ver nomes (escola, nível essencial). */
  nome: string | null
  /** Nulo para visitante, que não tem estrela. */
  grupo: Grupo | null
  papel: 'responsavel' | 'profissional' | 'escola' | 'visitante'
  /** Só a família recebe o nível dos outros. */
  nivel: Nivel | null
  /** Conselho do selo (por exemplo "CRM"). Nulo sem selo. */
  conselho: string | null
  verificado: boolean
  /** Falso: teve acesso e não tem mais. */
  ativo: boolean
  ehVoce: boolean
}

export interface PessoasDaCrianca {
  /** Falso no back de hoje (sem a rota de pessoas): a lista vem vazia e só a estrela de quem usa acende. */
  conhecidas: boolean
  pessoas: Pessoa[]
  estrelas: Record<Grupo, EstadoDaEstrela>
}

/** Quem enviou um documento, já resolvido para a tela. */
export interface QuemEnviou {
  /** Nulo quando o back esconde (laudo de outra pessoa ainda aguardando conferência). */
  id: string | null
  /** Nome da conta, pela lista de pessoas. Nulo para família, ou quando quem usa não vê nomes. */
  nome: string | null
  ehVoce: boolean
  verificado: boolean
  /** Pelo lado de onde veio o documento. Nulo no back de hoje quando o autor não é conhecido. */
  grupo: Grupo | null
}

/** Uma conferência de um laudo: a de quem enviou e a de um profissional que conferiu também. */
export interface QuemConferiu {
  id: string
  nome: string | null
  grupo: Grupo
  ehVoce: boolean
  verificado: boolean
  /** Instante. */
  em: string
}

// ---------------------------------------------------------------------------------------------
// Linha do tempo e registro
// ---------------------------------------------------------------------------------------------

/**
 * Situação de um registro na linha do tempo:
 * - `lendo`: enviado, o leitor ainda lê (no back de hoje vem como `aguardando`, que não separa);
 * - `aguardando`: lido, espera a conferência de quem enviou;
 * - `conferido`: valores em Exames (ou documento conferido sem valor);
 * - `sem_leitura`: o leitor não leu; espera o registro à mão de quem enviou;
 * - `manual`: registrado à mão (tipo e data informados);
 * - `nao_confirmado`: profissional perdeu o acesso sem conferir;
 * - `recusado`: o leitor recusou (só quem enviou vê, com o motivo em `recusa`).
 */
export type SituacaoDoRegistro =
  | 'lendo'
  | 'aguardando'
  | 'conferido'
  | 'sem_leitura'
  | 'manual'
  | 'nao_confirmado'
  | 'recusado'

/** Selos do registro, na ordem em que a tela mostra. O texto mora em src/textos. */
export type SeloDoRegistro =
  | 'aguardando_confirmacao'
  | 'conferido'
  | 'enviado_pela_familia'
  | 'sem_conferencia_do_medico'
  | 'verificado'
  | 'registrado_a_mao'
  | 'sem_leitura'
  | 'nao_confirmado'
  | 'recusado'

export interface Registro {
  /** O documento por trás do registro (também a chave do registro). */
  documentId: string
  /** `laudo`: laudo de exames (com ou sem valores); `manual`: registrado à mão. */
  tipo: 'laudo' | 'documento' | 'manual'
  /** Título já montado a partir do tipo, do laboratório ou do tipo informado ("Laudo de exames, Laboratório Quelvara"). */
  titulo: string
  situacao: SituacaoDoRegistro
  /** AAAA-MM-DD da coleta ou da data informada à mão. Nula: ainda sem data (lendo, recusado, back de hoje). */
  dataDoDocumento: string | null
  /** Instante em que entrou (o "enviado em" da meta). */
  enviadoEm: string
  /** O dia em que o registro fica no fio: a data do documento, ou o dia em que entrou quando ela falta. */
  dataNoFio: string
  laboratorio: string | null
  enviadoPor: QuemEnviou
  /** De que lado veio. Nulo no back de hoje. */
  origem: 'familia' | 'profissional' | null
  selos: SeloDoRegistro[]
  /** Valores que esperam decisão de quem pode conferir. Nulo para quem não confere, ou quando o back não diz. */
  valoresAConferir: number | null
  /**
   * Quem usa decide e confirma este laudo (quem enviou, ou validou), e ele aguarda. Só na situação `aguardando`. Sem a
   * bandeira do back (o da demonstração), vale "por tentativa" em todo item aguardando de quem tem a ação.
   */
  podeConferir: boolean
  /** Quem usa é o médico que ainda pode "Conferir também" este laudo da família. */
  podeConferirTambem: boolean
  /**
   * O laudo já lido espera quem usa (conferir o que enviou, ou conferir também). Falso quando o back não diz se a
   * leitura terminou (`statusDoDocumento`, LACUNA): "aguardando" também cobre o laudo ainda sendo lido.
   */
  esperaPorVoce: boolean
  /**
   * O laudo aguardando que quem usa pode conferir (o back diz, ou, sem a resposta dele, é o documento de quem usa e a
   * matriz deixa), sem se saber se a leitura terminou. É o caso dos dois backs vivos, que não mandam
   * `statusDoDocumento`: a tela diz só o que sabe ("1 laudo seu ainda não foi confirmado").
   */
  podeEsperarPorVoce: boolean
  /**
   * Quem usa pode ver a página (abre o visor e a miniatura). Sem a resposta do back, "não" só quando se sabe (a matriz
   * proíbe, ou dá "só os próprios" a um laudo de outra pessoa): a tela tenta a página e o 404 vira "sem papel".
   */
  podeAbrir: boolean
  /** Quem usa pode baixar a cópia limpa (com o código do dia). */
  podeBaixar: boolean
  /** Miniatura da primeira página, como endereço `data:image/png`. Nula sem página que quem usa possa ver. */
  miniatura: string | null
  /** Código da recusa do leitor, só no registro recusado. */
  recusa: string | null
  /** Quem conferiu, quando o back diz (LACUNA). Lista vazia: ninguém, ou o back não disse (ver a nota abaixo). */
  conferidoPor: QuemConferiu[]
  /**
   * Enviado pela família e nenhum profissional conferiu ainda. Falso: um profissional conferiu, ou o laudo é de
   * profissional. Nulo: o back não disse quem conferiu (sem `conferencias`): a tela não afirma nada.
   */
  semConferenciaDoMedico: boolean | null
}

export interface LinhaDoTempo {
  registros: Registro[]
  /** Os laudos que esperam por quem usa (conferir, ou conferir também), na ordem da lista. */
  esperamPorVoce: Registro[]
  /** Há registros mais antigos para pedir (`carregarMais` do gancho). */
  temMais: boolean
  /** Falso no back de hoje: a lista vem pela data de entrada, e `dataNoFio` é o dia em que entrou. */
  ordenadaPeloDocumento: boolean
}

// ---------------------------------------------------------------------------------------------
// Documento, leitura e conferência
// ---------------------------------------------------------------------------------------------

/** Uma página no andamento da leitura. */
export interface Pagina {
  numero: number
  estado: EstadoDaPagina
  confirmada: boolean
}

export interface Documento {
  id: string
  status: StatusDoDocumento
  /** A leitura ainda anda: o gancho consulta de novo sozinho (só nestes estados e com a aba visível). */
  emAndamento: boolean
  /** Código da recusa, no documento recusado. */
  recusa: string | null
  totalDePaginas: number | null
  paginas: Pagina[]
  /** Páginas que já passaram pela leitura (prontas ou que falharam), para "página 2 de 3". */
  paginasLidas: number
  laboratorio: string | null
  dataColeta: string | null
  dataLiberacao: string | null
  /** Instante do envio. */
  enviadoEm: string
  origem: 'familia' | 'profissional' | null
  enviadoPorVoce: boolean
  podeAbrir: boolean
  podeBaixar: boolean
  podeConferir: boolean
  podeConferirTambem: boolean
  /**
   * Quem usa pode descartar o laudo ainda não confirmado (a família, qualquer um; os outros, o que enviaram). Falso no
   * back sem a rota (o da demonstração) e em laudo que já tem página confirmada ou está num estado final.
   */
  podeDescartar: boolean
  conferidoPor: QuemConferiu[]
  /** Como no registro: nulo quando o back não disse quem conferiu. */
  semConferenciaDoMedico: boolean | null
  /**
   * A criança do documento, para o laudo de uma criança não abrir no endereço de outra (I8). Nula: o back não diz (os
   * dois backs vivos não dizem; LACUNA), e a tela confia no back.
   */
  childId: string | null
  /**
   * Quem usa pode mudar um valor do laudo que a família conferiu, antes de "Conferir também" (I10). Falso quando o back
   * não diz: nos dois backs vivos a mudança é recusada (404 antes de validar, 409 depois).
   */
  podeMudarDepoisDaFamilia: boolean
  /** A resposta como veio do contrato, para a máquina do envio (src/dominio/envio/maquina.ts). */
  doContrato: DocumentoDoContrato
}

/** Um valor lido no laudo, como a tela de conferir mostra. */
export interface ItemDaConferencia {
  /** O readingId: é ele que vai em `useDecidir`. */
  id: string
  pagina: number
  ordem: number
  /** Nome do catálogo; quando o leitor não reconheceu, o nome impresso. */
  nome: string
  nomeReconhecido: boolean
  /** O texto como está no papel. Texto do laudo: a tela escapa e limita o tamanho. */
  impresso: { exame: string | null; valor: string | null; unidade: string | null; referencia: string | null }
  /** O número que o leitor leu, na unidade que leu. */
  valorLido: number | null
  unidadeLida: string | null
  emDuvida: boolean
  /** Códigos de motivo da dúvida (lista aberta). */
  motivos: string[]
  /** Decisões que o back aceita para este item. */
  decisoesPossiveis: readonly Decisao[]
  decisao: Decisao | null
  /** O valor corrigido já guardado, na unidade guardada. */
  valorCorrigido: number | null
  faltaDecidir: boolean
  /** O que entra em Exames ao confirmar, na unidade guardada. Nulo: não entra (sem exame, "não é exame", sem decisão). */
  valorQueEntra: number | null
  /**
   * A unidade em que o valor fica em Exames, e a que vai em `unidadeCorrigida` ao corrigir. Quando o item vem sem ela
   * (back da dev, item que o leitor não converteu), é a do catálogo, pela série do exame. Nula: desconhecida.
   */
  unidadeGuardada: string | null
  /** A unidade em que a pessoa digita: a do papel quando a conversão é conhecida; senão, a guardada. */
  unidadeDoCampo: string | null
  /** Quanto multiplica o número do papel para chegar à unidade guardada (1: mesma unidade). Nulo: sem conversão. */
  fatorDoPapel: number | null
  /** Casas decimais do catálogo, para "Será guardado como 323.000 /mm³". */
  casasDecimais: number | null
  /**
   * Quem guardou a decisão. A médica nível tudo pode mudar um valor do laudo que a família conferiu, antes de
   * "Conferir também", e o valor mudado fica com o nome dela. Nulo: sem decisão, ou o back de hoje, que não diz.
   */
  decididaPor: { id: string; ehVoce: boolean; nome: string | null } | null
}

export interface PaginaDaConferencia {
  numero: number
  estado: EstadoDaPagina
  confirmada: boolean
  /** Os itens em dúvida, na ordem do laudo (os que a pessoa decide). */
  emDuvida: ItemDaConferencia[]
  /** Os lidos sem dúvida (recolhidos em "N valores lidos sem dúvida"). */
  semDuvida: ItemDaConferencia[]
  faltamDecidir: number
}

/** O que falta para confirmar o laudo inteiro. */
export type PendenciaDoLaudo =
  | { tipo: 'leitura_em_andamento' }
  | { tipo: 'decisoes'; itens: string[] }
  | { tipo: 'data_da_coleta'; problema: 'vazia' | 'formato' | 'futura' }

export interface Conferencia {
  documentId: string
  paginas: PaginaDaConferencia[]
  /** Todos os itens em dúvida do laudo, na ordem do laudo. */
  emDuvida: ItemDaConferencia[]
  faltamDecidir: number
  /** O valor da vez: o primeiro em dúvida ainda sem decisão. */
  daVez: { pagina: number; itemId: string } | null
  dataDaColeta: {
    /** A data que o leitor leu (AAAA-MM-DD), mesmo em dúvida. */
    lida: string | null
    situacao: 'aceitar' | 'confirmar' | null
    motivos: string[]
    /** Quem confirma precisa escrever ou confirmar a data (ela vai junto com "Confirmar laudo"). */
    precisaInformar: boolean
  }
  /** Falso: o nome impresso não bate com o cadastro (só aviso). Nulo: o leitor não achou o nome. */
  nomeConfere: boolean | null
  /**
   * Todas as páginas já passaram pela leitura. Só então "Confirmar laudo" vale (uma confirmação para o laudo
   * inteiro; no back de hoje, `useConfirmarLaudo` confirma página a página por baixo, no mesmo clique).
   */
  leituraTerminada: boolean
  totalDeValores: number
  /** Quantos valores entram em Exames se o laudo for confirmado agora. */
  valoresQueEntram: number
  /** Quantos ficam guardados sem gráfico (sem exame reconhecido ou "não é exame"). */
  valoresSemGrafico: number
}

// ---------------------------------------------------------------------------------------------
// Exames
// ---------------------------------------------------------------------------------------------

export interface PontoPequeno {
  dataColeta: string
  valor: number
}

/** Um exame da lista (GET /children/{id}/exams). */
export interface ExameDaLista {
  id: string
  /** Nome do catálogo, ou o código quando o catálogo não tem. */
  nome: string
  /** Identificador do grupo do catálogo (não é rótulo). */
  grupo: string | null
  unidade: string | null
  casasDecimais: number | null
  ultimo: PontoPequeno
  /** Número de valores conferidos. Nulo no back que não manda (o da demonstração). */
  coletas: number | null
  /** Pontos do gráfico pequeno, em ordem de coleta. Nulo no back que não manda (a lista busca a série de cada exame). */
  pontos: PontoPequeno[] | null
}

/** Um ponto da curva aberta. */
export interface PontoDaSerie {
  dataColeta: string
  valor: number
  laboratorio: string | null
  /** O texto impresso naquele laudo, mostrado como está. */
  referencia: string | null
  documentId: string
  enviadoPor: QuemEnviou
  origem: 'familia' | 'profissional' | null
  conferidoPor: QuemConferiu[]
  /** Como no registro: nulo quando o back não disse quem conferiu (ou de que lado veio o laudo). */
  semConferenciaDoMedico: boolean | null
  /** Quem usa pode abrir a página do laudo deste ponto. */
  podeVerLaudo: boolean
  /** Quem usa pode baixar a cópia limpa deste laudo (com o código do dia). */
  podeBaixar: boolean
}

export interface Serie {
  exameId: string
  nome: string
  unidade: string | null
  casasDecimais: number | null
  /** Em ordem de coleta. */
  pontos: PontoDaSerie[]
  /** As referências impressas diferentes, na ordem em que aparecem, como texto. */
  referencias: string[]
}

// ---------------------------------------------------------------------------------------------
// Sobre a criança, escola, avisos e observações
// ---------------------------------------------------------------------------------------------

/** Uma linha do cartão: "Título: texto" vira título e texto; linha sem dois-pontos fica só como texto. */
export interface LinhaDoSobre {
  titulo: string | null
  texto: string
  /** Convenção provisória do front: o título fala de crise ("Numa crise"). A escola mostra maior. */
  ehCrise: boolean
}

export interface SobreACrianca {
  /** O texto livre como a família escreveu. Nulo: ainda sem cartão. */
  texto: string | null
  /** O texto separado em linhas, sem as linhas vazias e sem título sem texto. */
  linhas: LinhaDoSobre[]
  /** Instante da versão. */
  escritoEm: string | null
  versaoId: string | null
}

/** Um aviso (alerta) da criança. */
export interface Aviso {
  id: string
  texto: string
  origem: 'familia' | 'profissional' | 'escola'
  /** Quem escreveu. Nulo na rota da escola, que só manda a origem. */
  autor: QuemEnviou | null
  criadoEm: string
  encerradoEm: string | null
  /** Quem usa já marcou ciente (ou não é destinatário). */
  lido: boolean
  /** A hora do ciente de quem usa. Nula: sem ciente, ou o back de hoje não manda na rota da escola. */
  cienteEm: string | null
  /** Quem usa é destinatário sem ciente: mostra "Marcar ciente". */
  podeMarcarCiente: boolean
}

export interface Observacao {
  id: string
  tema: string
  texto: string
  criadaEm: string
  autorId: string
  /** Escrita pela conta de quem usa. */
  daMinhaConta: boolean
  /** Nome da conta de escola que escreveu, pela lista de pessoas. Nulo quando não se sabe. */
  autorNome: string | null
}

/** A tela da escola (GET /children/{id}/school): cartão, avisos e observações, numa leitura só. Nunca exame. */
export interface VisaoDaEscola {
  sobre: SobreACrianca
  avisos: Aviso[]
  observacoes: Observacao[]
}

// ---------------------------------------------------------------------------------------------
// Pedidos das escritas
// ---------------------------------------------------------------------------------------------

/** O resultado de abrir o link de entrada: entrou, ou o código foi por SMS (aparelho novo). */
export type EntradaPeloLink = { entrou: true } | { entrou: false; canal: string }

/** O que baixar: a cópia limpa de um laudo ou a linha do tempo em PDF. */
export type OQueBaixar = { tipo: 'laudo'; documentId: string } | { tipo: 'linha_do_tempo'; childId: string }

export interface ArquivoBaixado {
  arquivo: Blob
  /** Nome sugerido para salvar. */
  nome: string
}
