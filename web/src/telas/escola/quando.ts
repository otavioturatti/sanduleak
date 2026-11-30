// Datas da tela da escola, do jeito da maquete (50-escola.html): "hoje às 7h40", "24/11 às 18h20", "hoje, 10h05".
// Quem lê com pressa reconhece "hoje" mais rápido que uma data; o ano só aparece quando não é o deste ano.
import { isoLocal } from '../../dominio/formatar.ts'

const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

function doisDigitos(n: number): string {
  return String(n).padStart(2, '0')
}

/** "7h40", "18h05": a hora como se fala. */
export function hora(instante: string): string {
  const d = new Date(instante)
  return `${d.getHours()}h${doisDigitos(d.getMinutes())}`
}

function ehHoje(d: Date, agora: Date): boolean {
  return isoLocal(d) === isoLocal(agora)
}

/** "24/11", ou "24/11/2025" quando não é deste ano. */
function diaCurto(d: Date, agora: Date): string {
  const dia = `${doisDigitos(d.getDate())}/${doisDigitos(d.getMonth() + 1)}`
  return d.getFullYear() === agora.getFullYear() ? dia : `${dia}/${d.getFullYear()}`
}

/** Quando o aviso chegou: "hoje às 7h40" ou "24/11 às 18h20". */
export function quandoChegou(instante: string, agora = new Date()): string {
  const d = new Date(instante)
  return ehHoje(d, agora) ? `hoje às ${hora(instante)}` : `${diaCurto(d, agora)} às ${hora(instante)}`
}

/** Quando o ciente foi marcado, depois de "Você marcou ciente": "hoje às 8h12" ou "em 25/11 às 7h55". */
export function quandoMarcou(instante: string, agora = new Date()): string {
  const d = new Date(instante)
  return ehHoje(d, agora) ? `hoje às ${hora(instante)}` : `em ${diaCurto(d, agora)} às ${hora(instante)}`
}

/** O dia da observação no cartão dela: "hoje, 10h05" ou "26/11". */
export function diaDaObservacao(instante: string, agora = new Date()): string {
  const d = new Date(instante)
  return ehHoje(d, agora) ? `hoje, ${hora(instante)}` : diaCurto(d, agora)
}

/** A data ao lado do fio, na lista inteira: "28 nov" em cima; embaixo, "hoje, 10h05" ou o ano. */
export function dataNoFio(instante: string, agora = new Date()): { principal: string; apoio: string } {
  const d = new Date(instante)
  return {
    principal: `${doisDigitos(d.getDate())} ${MESES[d.getMonth()] ?? ''}`,
    apoio: ehHoje(d, agora) ? `hoje, ${hora(instante)}` : String(d.getFullYear()),
  }
}

/** "Observação de hoje, 28/11/2026" no topo da tarefa; no telefone, sem o ano. */
export function hojeNoTopo(curto: boolean, agora = new Date()): string {
  const dia = `${doisDigitos(agora.getDate())}/${doisDigitos(agora.getMonth() + 1)}`
  return curto ? dia : `${dia}/${agora.getFullYear()}`
}
