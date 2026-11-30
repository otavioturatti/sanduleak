// Catálogo de exames do motor (GET /catalogo do módulo de ingestão, versão 0.1.0).
// Tirado de origin/turatti:poc/laudos-sinteticos/catalogo_exames.json pela mesma lista branca que o simulador usa
// (ia/simulador/montar_dados.py, resposta_do_catalogo): id, nome canônico, grupo, unidade canônica e casas decimais.
// O back transforma isto em exameNome, unidadePadrao e casasDecimais (Exams/*, Ingestion/IngestionClient.cs).

export interface ExameDoCatalogo {
  id: string
  nome: string
  grupo: string
  unidadePadrao: string
  casasDecimais: number
}

export const VERSAO_DO_CATALOGO = '0.1.0'

export const GRUPOS: Readonly<Record<string, string>> = {
  hematologia: 'Hematologia',
  bioquimica: 'Bioquímica',
  endocrinologia: 'Endocrinologia',
  monitoramento_terapeutico: 'Monitoramento terapêutico',
  vitaminas_minerais: 'Vitaminas e minerais',
}

export const CATALOGO: readonly ExameDoCatalogo[] = [
  { id: 'glicose_jejum', nome: 'Glicose de jejum', grupo: 'bioquimica', unidadePadrao: 'mg/dL', casasDecimais: 0 },
  { id: 'hemoglobina_glicada', nome: 'Hemoglobina glicada (HbA1c)', grupo: 'bioquimica', unidadePadrao: '%', casasDecimais: 1 },
  { id: 'insulina', nome: 'Insulina de jejum', grupo: 'endocrinologia', unidadePadrao: 'µUI/mL', casasDecimais: 1 },
  { id: 'colesterol_total', nome: 'Colesterol total', grupo: 'bioquimica', unidadePadrao: 'mg/dL', casasDecimais: 0 },
  { id: 'colesterol_hdl', nome: 'Colesterol HDL', grupo: 'bioquimica', unidadePadrao: 'mg/dL', casasDecimais: 0 },
  { id: 'colesterol_ldl', nome: 'Colesterol LDL', grupo: 'bioquimica', unidadePadrao: 'mg/dL', casasDecimais: 0 },
  { id: 'triglicerides', nome: 'Triglicerídeos', grupo: 'bioquimica', unidadePadrao: 'mg/dL', casasDecimais: 0 },
  { id: 'prolactina', nome: 'Prolactina', grupo: 'endocrinologia', unidadePadrao: 'ng/mL', casasDecimais: 1 },
  { id: 'tgo', nome: 'Aspartato aminotransferase (AST, TGO)', grupo: 'bioquimica', unidadePadrao: 'U/L', casasDecimais: 0 },
  { id: 'tgp', nome: 'Alanina aminotransferase (ALT, TGP)', grupo: 'bioquimica', unidadePadrao: 'U/L', casasDecimais: 0 },
  { id: 'ggt', nome: 'Gama-glutamiltransferase (GGT)', grupo: 'bioquimica', unidadePadrao: 'U/L', casasDecimais: 0 },
  { id: 'fosfatase_alcalina', nome: 'Fosfatase alcalina', grupo: 'bioquimica', unidadePadrao: 'U/L', casasDecimais: 0 },
  { id: 'bilirrubina_total', nome: 'Bilirrubina total', grupo: 'bioquimica', unidadePadrao: 'mg/dL', casasDecimais: 2 },
  { id: 'hemacias', nome: 'Hemácias (eritrócitos)', grupo: 'hematologia', unidadePadrao: 'milhões/mm³', casasDecimais: 2 },
  { id: 'hemoglobina', nome: 'Hemoglobina', grupo: 'hematologia', unidadePadrao: 'g/dL', casasDecimais: 1 },
  { id: 'hematocrito', nome: 'Hematócrito', grupo: 'hematologia', unidadePadrao: '%', casasDecimais: 1 },
  { id: 'vcm', nome: 'Volume corpuscular médio (VCM)', grupo: 'hematologia', unidadePadrao: 'fL', casasDecimais: 1 },
  { id: 'leucocitos', nome: 'Leucócitos', grupo: 'hematologia', unidadePadrao: '/mm³', casasDecimais: 0 },
  { id: 'neutrofilos', nome: 'Neutrófilos (contagem absoluta)', grupo: 'hematologia', unidadePadrao: '/mm³', casasDecimais: 0 },
  { id: 'plaquetas', nome: 'Plaquetas', grupo: 'hematologia', unidadePadrao: '/mm³', casasDecimais: 0 },
  { id: 'tsh', nome: 'Hormônio tireoestimulante (TSH)', grupo: 'endocrinologia', unidadePadrao: 'µUI/mL', casasDecimais: 2 },
  { id: 't4_livre', nome: 'Tiroxina livre (T4 livre)', grupo: 'endocrinologia', unidadePadrao: 'ng/dL', casasDecimais: 2 },
  { id: 'creatinina', nome: 'Creatinina', grupo: 'bioquimica', unidadePadrao: 'mg/dL', casasDecimais: 2 },
  { id: 'ureia', nome: 'Ureia', grupo: 'bioquimica', unidadePadrao: 'mg/dL', casasDecimais: 0 },
  { id: 'sodio', nome: 'Sódio', grupo: 'bioquimica', unidadePadrao: 'mEq/L', casasDecimais: 0 },
  { id: 'potassio', nome: 'Potássio', grupo: 'bioquimica', unidadePadrao: 'mEq/L', casasDecimais: 1 },
  { id: 'acido_valproico', nome: 'Ácido valproico (nível sérico)', grupo: 'monitoramento_terapeutico', unidadePadrao: 'µg/mL', casasDecimais: 1 },
  { id: 'carbamazepina', nome: 'Carbamazepina (nível sérico)', grupo: 'monitoramento_terapeutico', unidadePadrao: 'µg/mL', casasDecimais: 1 },
  { id: 'amonia', nome: 'Amônia', grupo: 'bioquimica', unidadePadrao: 'µmol/L', casasDecimais: 0 },
  { id: 'ferritina', nome: 'Ferritina', grupo: 'vitaminas_minerais', unidadePadrao: 'ng/mL', casasDecimais: 1 },
  { id: 'ferro_serico', nome: 'Ferro sérico', grupo: 'vitaminas_minerais', unidadePadrao: 'µg/dL', casasDecimais: 0 },
  { id: 'vitamina_d', nome: '25-hidroxivitamina D', grupo: 'vitaminas_minerais', unidadePadrao: 'ng/mL', casasDecimais: 1 },
  { id: 'vitamina_b12', nome: 'Vitamina B12', grupo: 'vitaminas_minerais', unidadePadrao: 'pg/mL', casasDecimais: 0 },
  { id: 'acido_folico', nome: 'Ácido fólico (folato sérico)', grupo: 'vitaminas_minerais', unidadePadrao: 'ng/mL', casasDecimais: 1 },
  { id: 'zinco', nome: 'Zinco', grupo: 'vitaminas_minerais', unidadePadrao: 'µg/dL', casasDecimais: 0 },
  { id: 'calcio', nome: 'Cálcio total', grupo: 'vitaminas_minerais', unidadePadrao: 'mg/dL', casasDecimais: 1 },
]

const POR_ID = new Map(CATALOGO.map((exame) => [exame.id, exame]))

export function exameDoCatalogo(id: string | null): ExameDoCatalogo | null {
  return id === null ? null : (POR_ID.get(id) ?? null)
}

/** Versões que o motor devolve em cada consulta (origin/turatti:ia/contrato/exemplos/versao.json). */
export const VERSOES_DO_MOTOR: Readonly<Record<string, string>> = {
  modulo: '0.1.0',
  leitura: '0.1.0',
  imagem_da_caixa: '0.1.0',
  isolamento: 'microvm',
  modelo: 'Qwen/Qwen3.5-4B',
  servidor_do_modelo: 'vLLM 0.34.0',
  pedido: '3',
  regras: '2',
  catalogo: VERSAO_DO_CATALOGO,
}

/** Versões numa consulta recusada (o motor não chegou a ler: consulta_recusada.json). */
export const VERSOES_DA_RECUSA: Readonly<Record<string, string>> = {
  modulo: '0.1.0',
  imagem_da_caixa: '0.1.0',
  isolamento: 'microvm',
}
