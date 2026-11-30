// Como a tela de enviar e conferir escreve tamanho de arquivo e a hora do envio. O título do laudo e o laboratório
// ficam em src/dominio/formatar.ts, que a linha do tempo também usa.
import { dataCurta, isoLocal, numero } from '../../dominio/formatar.ts'

/** "412 KB", "1,2 MB", "63 MB": o que a pessoa vê do tamanho do arquivo escolhido. */
export function tamanhoDoArquivo(bytes: number): string {
  const kb = bytes / 1024
  if (kb < 1024) return `${Math.max(1, Math.round(kb))} KB`
  const mb = kb / 1024
  if (mb >= 10) return `${Math.round(mb)} MB`
  const umaCasa = Math.round(mb * 10) / 10
  return `${numero(umaCasa, Number.isInteger(umaCasa) ? 0 : 1)} MB`
}

function hora(d: Date): string {
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

/** "hoje às 14:32", "ontem às 9:05", "em 27/11/2026 às 14:32". */
export function quando(instante: string, agora = new Date()): string {
  const d = new Date(instante)
  const dia = isoLocal(d)
  if (dia === isoLocal(agora)) return `hoje às ${hora(d)}`
  const ontem = new Date(agora)
  ontem.setDate(agora.getDate() - 1)
  if (dia === isoLocal(ontem)) return `ontem às ${hora(d)}`
  return `em ${dataCurta(dia)} às ${hora(d)}`
}

/** "hoje, 28/11/2026" ou "em 27/11/2026": o dia de uma conferência. */
export function diaDaConferencia(instante: string, agora = new Date()): string {
  const dia = isoLocal(new Date(instante))
  return dia === isoLocal(agora) ? `hoje, ${dataCurta(dia)}` : `em ${dataCurta(dia)}`
}

