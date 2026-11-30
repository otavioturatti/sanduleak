// O texto de cada selo e o desenho que ele usa (ui/Selo.tsx). O selo leva o ponto do fio: vazado em quem espera
// ("Aguardando confirmação"), cheio em quem foi conferido. Decisão do Arthur em 28/11/2026.
import type { SeloDoRegistro } from '../api/modelos.ts'

/** O desenho do selo, como em maquetes/fio.css. */
export type TipoDeSelo = 'aconferir' | 'conferido' | 'lendo' | 'familia' | 'manual' | 'naoConfirmado'

export const SELOS: Record<SeloDoRegistro, { texto: string; tipo: TipoDeSelo }> = {
  aguardando_confirmacao: { texto: 'Aguardando confirmação', tipo: 'aconferir' },
  conferido: { texto: 'Conferido', tipo: 'conferido' },
  enviado_pela_familia: { texto: 'Enviado pela família', tipo: 'familia' },
  sem_conferencia_do_medico: { texto: 'Sem conferência do médico', tipo: 'familia' },
  verificado: { texto: 'Verificado', tipo: 'familia' },
  registrado_a_mao: { texto: 'Registro à mão', tipo: 'manual' },
  sem_leitura: { texto: 'Sem leitura automática', tipo: 'manual' },
  nao_confirmado: { texto: 'Não confirmado', tipo: 'naoConfirmado' },
  recusado: { texto: 'Não foi lido', tipo: 'naoConfirmado' },
}

/** Selos que não vêm do registro. */
export const OUTROS_SELOS = {
  lendo: 'Lendo',
  aguardandoLeitura: 'Aguardando leitura',
  informadoPelaFamilia: 'Informado pela família',
} as const
