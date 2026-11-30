// Os documentos que esta conta enviou por esta aba (`useEnviarDocumento`). Servem de prova de "enviado por você" quando
// o back não diz (o da demonstração não manda `enviadoPorVoce`): só quem enviou daqui tem o documento nesta lista, e
// ela some com a conta (aoSair). É a mesma prova da prévia local do papel, que só existe para esses documentos.
import { aoSair } from './aoSair.ts'

const ENVIADOS = new Set<string>()

aoSair(() => ENVIADOS.clear())

export function marcarEnviadoNestaAba(documentId: string): void {
  ENVIADOS.add(documentId)
}

/** A lista, só para leitura: os adaptadores recebem no contexto. */
export const enviadosNestaAba: ReadonlySet<string> = ENVIADOS
