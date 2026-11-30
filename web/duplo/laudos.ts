// O que o motor simulado "leu" em cada página do acervo, escrito à mão a partir do texto impresso.
// Tudo fictício: paciente, laboratórios, médicos e endereços são inventados (ver duplo/acervo/).
// `impresso` é o texto como está na página; a referência sai como texto, nunca como faixa interpretada.
// Unidade e valor padrão seguem o catálogo (catalogo.ts): x10³/µL vira /mm³ multiplicando por 1000, e assim por diante.
import { exameDoCatalogo } from './catalogo.ts'
import type { Impresso } from './tipos.ts'

/** Item como o motor devolve em GET /leituras/{protocolo} (contrato do motor, seção 8.3). */
export interface ItemDoMotor {
  ordem: number
  impresso: Impresso
  exameId: string | null
  valor: number | null
  unidade: string | null
  valorPadrao: number | null
  unidadePadrao: string | null
  situacao: 'aceitar' | 'confirmar'
  motivos: string[]
  ajustes: string[]
}

export interface DataDaColetaDoMotor {
  valor: string | null
  situacao: 'aceitar' | 'confirmar'
  motivos: string[]
}

export interface DocumentoDoLaudo {
  laboratorio: string | null
  paciente: string | null
  dataColeta: DataDaColetaDoMotor | null
  dataLiberacao: string | null
}

export interface PaginaDoLaudo {
  /** Nome do arquivo em duplo/acervo/. */
  imagem: string
  itens: ItemDoMotor[]
}

export interface Laudo {
  documento: DocumentoDoLaudo
  paginas: PaginaDoLaudo[]
}

type ItemSemOrdem = Omit<ItemDoMotor, 'ordem'>

/** Número impresso com vírgula decimal para número. */
function numero(impresso: string): number {
  return Number(impresso.replace(/\./g, '').replace(',', '.'))
}

/**
 * Item lido sem dúvida: o exame foi reconhecido e o valor convertido para a unidade padrão do catálogo.
 * `fator` converte da unidade impressa para a padrão (1 quando são a mesma).
 */
export function lido(
  exame: string,
  valorImpresso: string,
  unidade: string,
  referencia: string | null,
  exameId: string,
  fator = 1,
): ItemSemOrdem {
  const catalogo = exameDoCatalogo(exameId)
  if (!catalogo) throw new Error(`Exame fora do catálogo: ${exameId}`)
  const valor = numero(valorImpresso)
  return {
    impresso: { exame, valor: valorImpresso, unidade, referencia },
    exameId,
    valor,
    unidade,
    valorPadrao: Number((valor * fator).toFixed(6)),
    unidadePadrao: catalogo.unidadePadrao,
    situacao: 'aceitar',
    motivos: [],
    ajustes: [],
  }
}

/** Põe a ordem (1, 2, 3...) na sequência em que os itens aparecem na página. */
export function numerar(itens: readonly ItemSemOrdem[]): ItemDoMotor[] {
  return itens.map((item, i) => ({ ...item, ordem: i + 1 }))
}

const PACIENTE = 'Benício Pedrassi Ervedal'

// ------------------------------------------------------------------------------------------------
// Laudo 01: Laboratório Quelvara, coleta 19/03/2024, liberação 20/03/2024 (acervo/laudo01-p1.png).
// ------------------------------------------------------------------------------------------------

export const ITENS_DO_LAUDO_01: readonly ItemSemOrdem[] = [
  lido('GLICOSE - SORO', '82', 'mg/dL', '70 a 99 mg/dL', 'glicose_jejum'),
  lido('HEMOGLOBINA GLICADA (HbA1c)', '5,1', '%', '4,0 a 5,6 %', 'hemoglobina_glicada'),
  lido('COLESTEROL TOTAL', '156', 'mg/dL', 'Desejável: Inferior a 170 mg/dL', 'colesterol_total'),
  lido('COLESTEROL HDL', '49', 'mg/dL', 'Desejável: Superior a 45 mg/dL', 'colesterol_hdl'),
  lido('COLESTEROL LDL (CALCULADO)', '95', 'mg/dL', 'Desejável: Inferior a 110 mg/dL', 'colesterol_ldl'),
  lido('TRIGLICERÍDEOS', '61', 'mg/dL', 'Desejável: Inferior a 75 mg/dL', 'triglicerides'),
  lido('TRANSAMINASE OXALACÉTICA (TGO)', '29', 'UI/L', 'Até 40 UI/L', 'tgo'),
  lido('TRANSAMINASE PIRÚVICA (TGP)', '16', 'UI/L', 'Até 35 UI/L', 'tgp'),
  lido('GAMA GT', '12', 'UI/L', '5 a 25 UI/L', 'ggt'),
  lido('CREATININA - SORO', '0,42', 'mg/dL', '0,30 a 0,70 mg/dL', 'creatinina'),
  lido('UREIA - SORO', '22', 'mg/dL', '11 a 36 mg/dL', 'ureia'),
  lido('SÓDIO', '141', 'mEq/L', '136 a 145 mEq/L', 'sodio'),
  lido('POTÁSSIO', '4,2', 'mEq/L', '3,5 a 5,1 mEq/L', 'potassio'),
  lido('INSULINA - SORO', '3,8', 'uUI/mL', '2,6 a 24,9 uUI/mL', 'insulina'),
  lido('PROLACTINA', '5,4', 'ng/mL', '4,0 a 15,2 ng/mL', 'prolactina'),
  lido('TSH - HORMÔNIO TIREOESTIMULANTE', '1,94', 'uUI/mL', '0,64 a 6,27 uUI/mL', 'tsh'),
  lido('T4 LIVRE', '1,18', 'ng/dL', '0,80 a 1,70 ng/dL', 't4_livre'),
]

export const DOCUMENTO_DO_LAUDO_01: DocumentoDoLaudo = {
  laboratorio: 'Laboratório Quelvara de Análises Clínicas',
  paciente: PACIENTE,
  dataColeta: { valor: '2024-03-19', situacao: 'aceitar', motivos: [] },
  dataLiberacao: '2024-03-20',
}

/** Página 2 do laudo 01, gerada para o cenário de duas páginas (acervo/laudo01-p2.png). */
export const ITENS_DO_LAUDO_01_PAGINA_2: readonly ItemSemOrdem[] = [
  lido('FERRITINA', '41,7', 'ng/mL', '7,0 a 140,0 ng/mL', 'ferritina'),
  lido('FERRO SÉRICO', '82', 'µg/dL', '50 a 120 µg/dL', 'ferro_serico'),
  lido('VITAMINA B12', '512', 'pg/mL', '211 a 911 pg/mL', 'vitamina_b12'),
  lido('ZINCO', '87', 'µg/dL', '70 a 120 µg/dL', 'zinco'),
  lido('CÁLCIO TOTAL - SORO', '9,6', 'mg/dL', '8,8 a 10,8 mg/dL', 'calcio'),
  lido('HEMOGLOBINA', '13,1', 'g/dL', '11,5 a 15,5 g/dL', 'hemoglobina'),
]

// ------------------------------------------------------------------------------------------------
// Laudo 02: Lumeral Medicina Diagnóstica, coleta 12/08/2024, emissão 13/08/2024 (acervo/laudo02-p1.png).
// ------------------------------------------------------------------------------------------------

export const ITENS_DO_LAUDO_02: readonly ItemSemOrdem[] = [
  lido('Eritrócitos', '4,62', 'x10⁶/µL', 'Até 11 anos: 4,00 - 5,20\n12 a 17 anos: 4,10 - 5,50', 'hemacias'),
  lido('Hemoglobina', '13,2', 'g/dL', 'Até 11 anos: 11,5 - 15,5\n12 a 17 anos: 12,0 - 16,0', 'hemoglobina'),
  lido('Hematócrito', '39,2', '%', 'Até 11 anos: 35,0 - 45,0\n12 a 17 anos: 36,0 - 46,0', 'hematocrito'),
  lido('Volume corpuscular médio (VCM)', '84,9', 'fL', 'Até 11 anos: 77,0 - 95,0\n12 a 17 anos: 78,0 - 95,0', 'vcm'),
  lido('Leucócitos totais', '5,21', 'x10³/µL', 'Até 11 anos: 4,50 - 13,50\n12 a 17 anos: 4,50 - 13,00', 'leucocitos', 1000),
  lido('Neutrófilos totais', '2,69', 'x10³/µL', 'Até 11 anos: 1,50 - 8,00\n12 a 17 anos: 1,80 - 8,00', 'neutrofilos', 1000),
  lido('Contagem de plaquetas', '323', 'x10³/µL', '150 - 450', 'plaquetas', 1000),
  lido('Glicemia de jejum', '89', 'mg/dL', '70 - 99', 'glicose_jejum'),
  lido('Hemoglobina glicada (A1c)', '5,4', '%', '4,0 - 5,6', 'hemoglobina_glicada'),
  lido('Colesterol total', '146', 'mg/dL', 'Desejável: < 170', 'colesterol_total'),
  lido('HDL colesterol', '55', 'mg/dL', 'Desejável: > 45', 'colesterol_hdl'),
  lido('LDL colesterol', '79', 'mg/dL', 'Desejável: < 110', 'colesterol_ldl'),
  lido('Triglicérides', '60', 'mg/dL', 'Desejável (0 a 9 anos): < 75\nDesejável (10 a 19 anos): < 90', 'triglicerides'),
  lido('AST (TGO)', '36', 'U/L', '≤ 40', 'tgo'),
]

export const DOCUMENTO_DO_LAUDO_02: DocumentoDoLaudo = {
  laboratorio: 'Lumeral Medicina Diagnóstica',
  paciente: PACIENTE,
  dataColeta: { valor: '2024-08-12', situacao: 'aceitar', motivos: [] },
  dataLiberacao: '2024-08-13',
}

// ------------------------------------------------------------------------------------------------
// Laudos antigos do estado "base", já conferidos (acervo/antigo-2023-04.png e antigo-2023-10.png).
// Existem para as curvas nascerem com mais de um ponto.
// ------------------------------------------------------------------------------------------------

export const LAUDO_ANTIGO_DE_ABRIL: Laudo = {
  documento: {
    laboratorio: 'Laboratório Quelvara de Análises Clínicas',
    paciente: PACIENTE,
    dataColeta: { valor: '2023-04-11', situacao: 'aceitar', motivos: [] },
    dataLiberacao: '2023-04-12',
  },
  paginas: [
    {
      imagem: 'antigo-2023-04.png',
      itens: numerar([
        lido('GLICOSE - SORO', '84', 'mg/dL', '70 a 99 mg/dL', 'glicose_jejum'),
        lido('HEMOGLOBINA GLICADA (HbA1c)', '5,2', '%', '4,0 a 5,6 %', 'hemoglobina_glicada'),
        lido('COLESTEROL TOTAL', '151', 'mg/dL', 'Desejável: Inferior a 170 mg/dL', 'colesterol_total'),
        lido('HEMOGLOBINA', '12,9', 'g/dL', '11,5 a 15,5 g/dL', 'hemoglobina'),
      ]),
    },
  ],
}

export const LAUDO_ANTIGO_DE_OUTUBRO: Laudo = {
  documento: {
    laboratorio: 'Laboratório Quelvara de Análises Clínicas',
    paciente: PACIENTE,
    dataColeta: { valor: '2023-10-17', situacao: 'aceitar', motivos: [] },
    dataLiberacao: '2023-10-18',
  },
  paginas: [
    {
      imagem: 'antigo-2023-10.png',
      itens: numerar([
        lido('GLICOSE - SORO', '80', 'mg/dL', '70 a 99 mg/dL', 'glicose_jejum'),
        lido('HEMOGLOBINA GLICADA (HbA1c)', '5,0', '%', '4,0 a 5,6 %', 'hemoglobina_glicada'),
        lido('COLESTEROL TOTAL', '160', 'mg/dL', 'Desejável: Inferior a 170 mg/dL', 'colesterol_total'),
        lido('HEMOGLOBINA', '13,0', 'g/dL', '11,5 a 15,5 g/dL', 'hemoglobina'),
      ]),
    },
  ],
}
