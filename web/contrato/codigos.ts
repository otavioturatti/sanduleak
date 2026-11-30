// Códigos que o back devolve. Fonte: origin/kristina (d4f1cdb, igual ao backend/ da dev em 76ea066), pasta backend/src.
// O back devolve código; o texto de tela mora em src/textos. Nenhum código aqui é texto para a pessoa ler.
// Quando o back mudar, o script conferir-fonte acusa a diferença.

/** Estados do documento (Documents/Contracts/DocumentStatus.cs). */
export const STATUS_DO_DOCUMENTO = [
  'recebido',
  'limpando',
  'aguardando_leitura',
  'lendo',
  'aguardando_conferencia',
  'sem_leitura_automatica',
  'conferido',
  'nao_confirmado',
  'recusado',
  'indisponivel_no_motor',
] as const
export type StatusDoDocumento = (typeof STATUS_DO_DOCUMENTO)[number]

/**
 * Estados do documento que existem no back e nunca chegam ao front. "descartado" (DocumentStatus.cs, desde d4f1cdb):
 * depois de POST /documents/{id}/discard o documento deixa de existir para quem olha (404 no GET, nas leituras, na
 * página, na decisão, na confirmação e no download; fora da linha do tempo). Fica fora de STATUS_DO_DOCUMENTO de
 * propósito: nenhuma resposta o traz, e as telas não precisam de texto para ele. O servidor falso guarda o estado.
 */
export const STATUS_QUE_NAO_CHEGA = ['descartado'] as const
/** Todo estado do documento no back, inclusive os que não chegam ao front (para o servidor falso). */
export type StatusNoBack = StatusDoDocumento | (typeof STATUS_QUE_NAO_CHEGA)[number]

/**
 * Estados em que a leitura ainda anda. Só neles vale consultar o documento de novo.
 * Cada consulta permitida vira um evento no registro de acessos que a família vê,
 * então fora destes estados o front não consulta sozinho.
 */
export const STATUS_EM_ANDAMENTO = ['recebido', 'limpando', 'aguardando_leitura', 'lendo'] as const satisfies readonly StatusDoDocumento[]

/**
 * A imagem da página só existe nestes estados (Documents/Paginas/PaginaDoDocumento.cs, lista ComImagem).
 * Fora deles o back responde 404. A imagem vem com no-store e cada busca é registrada: buscar uma vez só.
 */
export const STATUS_COM_IMAGEM = [
  'aguardando_leitura',
  'lendo',
  'aguardando_conferencia',
  'sem_leitura_automatica',
  'conferido',
  'nao_confirmado',
] as const satisfies readonly StatusDoDocumento[]

/** Estados de cada página (Ingestion/Contracts/IngestionContracts.cs). */
export const ESTADO_DA_PAGINA = ['aguardando', 'lendo', 'pronta', 'falhou'] as const
export type EstadoDaPagina = (typeof ESTADO_DA_PAGINA)[number]

/** Situação de cada item lido e da data da coleta. Nos dois casos a pessoa confirma a página. */
export const SITUACAO_DA_LEITURA = ['aceitar', 'confirmar'] as const
export type SituacaoDaLeitura = (typeof SITUACAO_DA_LEITURA)[number]

/** Decisões aceitas em POST /readings/{id}/decision. */
export const DECISAO = ['certo', 'corrigido', 'nao_e_exame'] as const
export type Decisao = (typeof DECISAO)[number]

/** Motivos de confirmação de um item (contrato do motor, seção 8.4). O motor pode ganhar motivos novos. */
export const MOTIVOS_DO_ITEM = [
  'nome_nao_reconhecido',
  'nome_ambiguo',
  'valor_nao_numerico',
  'valor_com_sinal',
  'unidade_incompativel',
  'fora_da_faixa_plausivel',
  'titulo_de_secao_com_valor',
  'valor_sem_nome',
  'exame_sem_valor',
  'pagina_suspeita',
  'sem_unidade_para_converter',
] as const
export type MotivoDoItem = (typeof MOTIVOS_DO_ITEM)[number]

/** Motivos de confirmação da data da coleta. */
export const MOTIVOS_DA_DATA = [
  'sem_data_de_coleta',
  'data_invalida',
  'data_diferente_entre_paginas',
  'coleta_depois_da_liberacao',
  'coleta_longe_da_liberacao',
] as const
export type MotivoDaData = (typeof MOTIVOS_DA_DATA)[number]

/** Recusas do documento. Em toda recusa o arquivo foi apagado: a pessoa envia de novo. */
export const RECUSAS = [
  'grande_demais',
  'tipo_nao_aceito',
  'fora_da_lista_de_ficticios',
  'limite_diario',
  'senha_de_abertura',
  'paginas_demais',
  'pagina_grande_demais',
  'nao_abriu',
  'tempo_esgotado',
  'memoria_esgotada',
] as const
export type Recusa = (typeof RECUSAS)[number]

/** Perfil da pessoa numa criança (Access/Contracts/AccessContracts.cs). Nulo enquanto o vínculo espera o time. */
export const PERFIL = [
  'responsavel',
  'profissional_tudo',
  'profissional_essencial',
  'escola',
  'visitante',
  'revogado',
] as const
export type Perfil = (typeof PERFIL)[number]

export const NIVEL = ['tudo', 'essencial'] as const
export type Nivel = (typeof NIVEL)[number]

export const VINCULO = ['pendente', 'aprovado', 'recusado'] as const
export type Vinculo = (typeof VINCULO)[number]

/** Linha do tempo (Timeline/Registros/LinhaDoTempo.cs). O recusado só aparece para quem o enviou. */
export const TIPO_DO_REGISTRO = ['exame', 'documento', 'manual'] as const
export type TipoDoRegistro = (typeof TIPO_DO_REGISTRO)[number]

/**
 * "recusado" sai desde d4f1cdb (LinhaDoTempo.cs:57,62-63), só para quem enviou, com o código em `recusa`. Não sai da
 * linha dele: no back o recusado é estado final e não se descarta.
 */
export const STATUS_DO_REGISTRO = ['conferido', 'aguardando', 'sem_leitura_automatica', 'nao_confirmado', 'recusado'] as const
export type StatusDoRegistro = (typeof STATUS_DO_REGISTRO)[number]

/** Origem de um alerta (Alerts/Alertas.cs). */
export const ORIGEM = ['familia', 'profissional', 'escola'] as const
export type Origem = (typeof ORIGEM)[number]

/** Tipo de conta (identity.users.kind). Escola e instrutor caem no mesmo perfil "escola". */
export const TIPO_DE_CONTA = ['responsavel', 'profissional', 'escola', 'instrutor', 'visitante', 'revisor'] as const
export type TipoDeConta = (typeof TIPO_DE_CONTA)[number]

/** Limites que o back aplica e a tela repete para avisar antes de enviar. */
export const LIMITES = {
  laudoBytes: 52_428_800,
  provaBytes: 10_485_760,
  nomeDaCrianca: 200,
  sobreACrianca: 4000,
  alerta: 1000,
  tipoInformado: 100,
  itensPorPagina: 50,
} as const

/** Prefixo do campo `type` dos erros do próprio back. Erro do framework (401, 429) vem com outro prefixo. */
export const PREFIXO_DE_ERRO = 'https://sanduleak.local/erros/'

/**
 * Códigos de erro do back, com o status HTTP em que aparecem.
 * Tirados de todas as chamadas a Problems.Of em backend/src (28 códigos) mais o 404 de Problems.NotFound.
 */
export const ERROS = {
  dados_invalidos: 400,
  link_invalido: 400,
  codigo_invalido: 400,
  codigo_desconhecido: 400,
  convite_invalido: 400,
  cursor_invalido: 400,
  data_coleta_obrigatoria: 400,
  decisao_invalida: 400,
  origem_invalida: 403,
  codigo_do_dia: 403,
  nao_encontrado: 404,
  conta_de_outro_tipo: 409,
  contato_em_uso: 409,
  decisoes_pendentes: 409,
  documento_com_leitura: 409,
  documento_de_profissional: 409,
  entre_na_conta: 409,
  ja_decidido: 409,
  ja_e_responsavel: 409,
  ja_tem_acesso: 409,
  pagina_ja_confirmada: 409,
  proprio_item: 409,
  troca_recente: 409,
  tamanho_ausente: 411,
  grande_demais: 413,
  downloads_travados: 423,
  motor_falhou: 502,
  motor_indisponivel: 503,
  motor_ocupado: 503,
} as const
export type CodigoDeErro = keyof typeof ERROS

/** Formatos que o back confere antes de aceitar. */
export const FORMATO = {
  /** Identificador do aparelho: gerado uma vez por navegador. */
  deviceId: /^[A-Za-z0-9_-]{1,64}$/,
  /** Celular, com ou sem o sinal de mais. */
  celular: /^\+?[0-9]{10,15}$/,
  dia: /^\d{4}-\d{2}-\d{2}$/,
  codigoDeSeisDigitos: /^\d{6}$/,
} as const
