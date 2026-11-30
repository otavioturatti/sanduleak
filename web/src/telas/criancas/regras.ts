// Regras da lista de crianças e de criar o histórico, sem tela.
// Limites do back: nome de 1 a 200 letras; data não futura, de 1900 em diante; dois arquivos PDF, JPEG ou PNG, de
// até 10 MB cada (CriarHistorico.cs:38-53; BondProofs.cs:13-38). O back confere tudo de novo, inclusive o
// conteúdo do arquivo: a tela confere antes para dizer o problema no lugar certo.
import { LIMITES, type TipoDeConta } from '../../../contrato/codigos.ts'
import type { CriancaDaLista } from '../../api/modelos.ts'
import { casaDaCrianca } from '../../moldura/permissoes.ts'
import { dataDigitadaParaIso } from '../../ui/mascara.ts'

// ---------------------------------------------------------------------------------------------
// A lista
// ---------------------------------------------------------------------------------------------

/** Acima disto a lista passa da altura da tela: entra o campo que filtra pelo nome e o alto fica preso. */
export const CABEM_NA_TELA = 8

/**
 * Quantas crianças cabem numa janela do computador com esta altura, sem a página rolar: o alto do céu encolhe com a
 * janela baixa (ui/ceuInteiro.module.css, --aperto), cada linha tem 54 px e a nota do fim, com o respiro, uns 66.
 * Em 900 px cabem 8; em 650, 6. Passou disso, o alto fica preso e só a lista rola.
 */
export function cabemNaJanela(altura: number): number {
  const aperto = Math.min(280, Math.max(0, 900 - altura))
  const alto = 380 - aperto * 0.5286 + (20 - aperto * 0.0357)
  const pe = 42 + (24 - aperto * 0.05)
  return Math.max(1, Math.floor((altura - alto - pe) / 54))
}

/**
 * As crianças que levam a alguma tela. Acesso encerrado não tem tela nenhuma desta conta: sai da lista. O vínculo que
 * espera o time só leva a alguma tela para a família (moldura/permissoes.ts).
 */
export function criancasComCasa(lista: readonly CriancaDaLista[], contaDeFamilia = true): CriancaDaLista[] {
  return lista.filter((c) => casaDaCrianca(c, contaDeFamilia) !== null)
}

/** O papel de quem usa na criança. Sai do perfil, nunca só do nível. */
export function papelNaLista(c: CriancaDaLista): string {
  if (c.vinculo === 'recusado') return 'Não aprovado'
  if (c.vinculo === 'pendente' || c.perfil === null) return 'Aguardando o time'
  if (c.perfil === 'responsavel') return 'Responsável'
  if (c.perfil === 'profissional_tudo') return 'Saúde, nível tudo'
  if (c.perfil === 'profissional_essencial') return 'Saúde, nível essencial'
  if (c.perfil === 'escola') return 'Escola'
  if (c.perfil === 'visitante') return c.nivel ? `Visita, nível ${c.nivel}` : 'Visita'
  return 'Sem acesso'
}

/** "2 laudos esperam você conferir". Nulo sem pendência (ou no back de hoje, que não diz). */
export function textoDaPendencia(laudos: number | null): string | null {
  if (laudos === null || laudos <= 0) return null
  return laudos === 1 ? '1 laudo espera você conferir' : `${laudos} laudos esperam você conferir`
}

function semAcento(texto: string): string {
  return texto.normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase('pt-BR')
}

function nomeComparavel(nome: string): string {
  return semAcento(nome).trim().replace(/\s+/g, ' ')
}

/**
 * Depois de um envio que falhou sem resposta clara, o histórico pode ter sido criado. Antes de mandar de novo, a tela
 * busca a lista e procura uma criança que não estava nela antes do envio, com o mesmo nome. Achou: é o histórico que
 * acabou de ser criado, e a tela vai ao aguardando dele em vez de criar outro.
 */
export function acharHistoricoCriado(
  antes: ReadonlySet<string>,
  depois: readonly Pick<CriancaDaLista, 'id' | 'nome'>[],
  nome: string,
): string | null {
  const procurado = nomeComparavel(nome)
  return depois.find((c) => !antes.has(c.id) && nomeComparavel(c.nome) === procurado)?.id ?? null
}

/** Filtra pelo nome, a cada letra, sem ligar para acento nem maiúscula; cada palavra digitada tem de aparecer. */
export function filtrarPeloNome<T extends { nome: string }>(lista: readonly T[], busca: string): T[] {
  const palavras = semAcento(busca).split(/\s+/).filter(Boolean)
  if (palavras.length === 0) return [...lista]
  return lista.filter((c) => {
    const nome = semAcento(c.nome)
    return palavras.every((p) => nome.includes(p))
  })
}

/** O começo para quem não tem nenhuma criança: a família cria o histórico; as outras contas entram por convite. */
export type Comeco = 'familia' | 'saude' | 'escola'

export function comecoDaConta(tipo: TipoDeConta | null): Comeco {
  if (tipo === 'escola' || tipo === 'instrutor') return 'escola'
  if (tipo === 'profissional' || tipo === 'visitante' || tipo === 'revisor') return 'saude'
  // Sem "quem sou eu" (back de hoje) a tela não sabe: toda primeira entrada sem convite é conta de família.
  return 'familia'
}

export type EstadoDoVinculo = 'pendente' | 'aprovado' | 'recusado'

/** O vínculo da família com o histórico que ela criou. Aprovado só vale com o perfil de responsável já ativo. */
export function estadoDoVinculo(crianca: Pick<CriancaDaLista, 'vinculo' | 'perfil'>): EstadoDoVinculo {
  if (crianca.vinculo === 'recusado') return 'recusado'
  if (crianca.vinculo === 'aprovado' && crianca.perfil === 'responsavel') return 'aprovado'
  return 'pendente'
}

// ---------------------------------------------------------------------------------------------
// Criar o histórico
// ---------------------------------------------------------------------------------------------

export function erroDoNome(nome: string): string | null {
  const limpo = nome.trim()
  if (limpo === '') return 'Escreva o nome completo da criança.'
  if (limpo.length > LIMITES.nomeDaCrianca) return `O nome passou de ${LIMITES.nomeDaCrianca} letras.`
  return null
}

/** Hoje, no relógio de quem usa, como AAAA-MM-DD. */
export function hojeIso(agora: Date = new Date()): string {
  const dois = (n: number) => String(n).padStart(2, '0')
  return `${agora.getFullYear()}-${dois(agora.getMonth() + 1)}-${dois(agora.getDate())}`
}

/** A data digitada ("31/08/2017") vira "2017-08-31", ou diz o que está errado. */
export function lerNascimento(digitado: string, hoje: string): { iso: string } | { erro: string } {
  if (digitado.trim() === '') return { erro: 'Escreva a data de nascimento.' }
  const iso = dataDigitadaParaIso(digitado)
  if (iso === null) return { erro: 'Confira a data: dia, mês e ano, como 31/08/2017.' }
  if (iso > hoje) return { erro: 'A data de nascimento não pode ser depois de hoje.' }
  if (iso < '1900-01-01') return { erro: 'Use uma data de 1900 em diante.' }
  return { iso }
}

const TIPOS_ACEITOS = ['application/pdf', 'image/jpeg', 'image/png']
const EXTENSOES_ACEITAS = /\.(pdf|jpe?g|png)$/i

/** O que o seletor de arquivo do sistema mostra primeiro. O back confere o conteúdo de novo. */
export const ACEITA = '.pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png'

export function erroDoArquivo(arquivo: { name: string; type: string; size: number }): string | null {
  const tipoOk = TIPOS_ACEITOS.includes(arquivo.type) || (arquivo.type === '' && EXTENSOES_ACEITAS.test(arquivo.name))
  if (!tipoOk) return 'Este arquivo não é PDF, JPG nem PNG. Escolha outro.'
  if (arquivo.size === 0) return 'Este arquivo está vazio. Escolha outro.'
  if (arquivo.size > LIMITES.provaBytes) return 'Este arquivo passa de 10 MB. Escolha outro, menor.'
  return null
}

/** "1,2 MB", "840 KB": como a pessoa vê o tamanho no próprio computador. */
export function tamanhoLegivel(bytes: number): string {
  const mega = 1024 * 1024
  if (bytes < mega) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  const valor = (Math.round((bytes / mega) * 10) / 10).toFixed(1).replace('.', ',').replace(/,0$/, '')
  return `${valor} MB`
}

export interface Preenchido {
  nome: boolean
  nascimento: boolean
  documentos: number
}

/** O que ainda falta para enviar ("Falta 1 documento"). Nulo: pode enviar. */
export function oQueFalta({ nome, nascimento, documentos }: Preenchido): string | null {
  const docs = 2 - documentos
  const campos = (nome ? 0 : 1) + (nascimento ? 0 : 1)
  if (campos === 0 && docs === 0) return null
  if (campos === 0) return docs === 1 ? 'Falta 1 documento' : 'Faltam 2 documentos'
  if (campos + docs === 1) return nome ? 'Falta a data' : 'Falta o nome'
  return `Faltam ${campos + docs} itens`
}
