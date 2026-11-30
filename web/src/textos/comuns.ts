// Palavras que aparecem em toda tela. As palavras do sistema estão em web/maquetes/LEIA.md: "laudo", "valor",
// "exame", "gráfico", "conferir", "Confirmar laudo" (uma confirmação por laudo desde a rodada 2; a maquete ainda diz
// "Confirmar página"), "Guardar", "Mudar", "Não é exame", "Enviado por", "Voltar".
// Nada aqui promete "pronto", "garantido" ou "100%"; nenhum texto interpreta valor (npm run conferir-regras).
import type { Grupo } from '../api/modelos.ts'

export const FICTICIO = 'Só dado fictício'

export const NAVEGACAO = {
  rotulo: 'Seções',
  linhaDoTempo: 'Linha do tempo',
  exames: 'Exames',
} as const

export const ACOES = {
  enviarDocumento: 'Enviar documento',
  voltar: 'Voltar',
  voltarALinhaDoTempo: 'Voltar à linha do tempo',
  voltarParaAEscola: 'Voltar para a escola',
  criancas: 'Crianças',
  sair: 'Sair',
  conta: 'Conta',
  fechar: 'Fechar',
  tentarDeNovo: 'Tentar de novo',
  irParaAsCriancas: 'Ir para as crianças',
  entrar: 'Entrar',
} as const

export const GRUPOS: Record<Grupo, string> = {
  familia: 'Família',
  saude: 'Saúde',
  escola: 'Escola',
}

/** Embaixo do nome do grupo, na constelação, quando a tela não tem nomes para mostrar. */
export const ESTRELA = {
  voce: 'Você',
  presente: 'já cuida',
  apagada: 'Ninguém ainda',
} as const

export const CONTA = {
  titulo: 'Conta',
  entrouComo: 'Você entrou como',
  semNome: 'Você entrou nesta conta.',
  criancasAjuda: (quantas: number) =>
    quantas > 1 ? `Escolher outra criança. Você acompanha ${quantas}.` : 'Ver a lista de crianças.',
  sairAjuda: 'Sai só deste aparelho.',
} as const

export const CARREGANDO = {
  abrindo: 'Abrindo',
  buscando: (oQue: string) => `Buscando ${oQue}`,
} as const
