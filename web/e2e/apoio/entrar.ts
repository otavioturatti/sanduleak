// Entrar com uma das contas fictícias do servidor falso (duplo/cenarios.ts, PESSOAS) num roteiro de ponta a ponta.
// Três jeitos, do mais curto ao mais completo:
// - `entrarComo`: o atalho /__duplo/entrar abre a sessão e leva ao destino (só com o servidor falso; não testa a tela
//   de entrada, serve aos roteiros das outras telas);
// - `entrarPeloLink`: o caminho do back pela API (pedir o link, ler a caixa de saída, abrir com o aparelho confiável),
//   sem depender da tela de entrada;
// - `pedirLinkDeEntrada`: só pede o link e devolve o endereço e o token, para o roteiro da tela de entrada abrir.
import type { Page } from '@playwright/test'
import { CRIANCA, OUTRAS_CRIANCAS, PESSOAS, type ChaveDaPessoa } from '../../duplo/cenarios.ts'
import { IDS_DO_ESTADO_BASE } from '../../duplo/estado-inicial.ts'
import { ENDERECO_DO_DUPLO, codigoDoAviso, esperarAviso, soNoServidorFalso, tokenDoLink } from './duplo.ts'

export { CRIANCA, IDS_DO_ESTADO_BASE, OUTRAS_CRIANCAS, PESSOAS, type ChaveDaPessoa }

/** A origem do front, a mesma que o servidor falso aceita nos pedidos que mudam dado. */
export const ORIGEM_DO_FRONT = `http://localhost:${process.env.PORTA_FRONT ?? 5173}`

/** O mesmo nome que src/sessao/aparelho.ts usa para guardar o identificador do aparelho. */
const CHAVE_DO_APARELHO = 'sdlk_aparelho'

/** Abre a sessão da pessoa pelo atalho do servidor falso e vai ao destino (padrão: a lista de crianças). */
export async function entrarComo(page: Page, chave: ChaveDaPessoa, destino = '/criancas'): Promise<void> {
  soNoServidorFalso('/__duplo/entrar')
  await page.goto(`/__duplo/entrar?pessoa=${chave}&destino=${encodeURIComponent(destino)}`)
}

/**
 * Pede o link de entrada da pessoa (o back responde 202 exista ou não a conta) e lê na caixa de saída.
 * `link` é o endereço completo como vai no e-mail (`<origem>/entrar#t=<token>`).
 */
export async function pedirLinkDeEntrada(chave: ChaveDaPessoa): Promise<{ link: string; token: string }> {
  soNoServidorFalso('a caixa de saída do servidor falso')
  const pessoa = PESSOAS[chave]
  const desde = new Date(Date.now() - 1000)
  const resposta = await fetch(`${ENDERECO_DO_DUPLO}/api/v1/auth/link`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Origin: ORIGEM_DO_FRONT },
    body: JSON.stringify({ email: pessoa.email, celular: pessoa.celular }),
  })
  if (resposta.status !== 202) throw new Error(`Pedir o link deu ${resposta.status}`)
  const texto = (await esperarAviso(pessoa.email, desde)).texto
  const link = /(https?:\/\/\S+#t=[A-Za-z0-9_-]+)/.exec(texto)?.[1]
  if (!link) throw new Error('O aviso não traz o link de entrada')
  return { link, token: tokenDoLink(texto) }
}

/** O código do SMS que chegou para a pessoa depois de `desde` (código de aparelho novo ou código do dia). */
export async function codigoDoSms(chave: ChaveDaPessoa, desde: Date): Promise<string> {
  return codigoDoAviso((await esperarAviso(PESSOAS[chave].celular, desde)).texto)
}

/**
 * Entra pelo caminho do back, de dentro da página: guarda o aparelho confiável da pessoa (como se ela já tivesse
 * entrado neste navegador), pede o link e abre com ele. Termina numa página da origem do front, sem tela nenhuma:
 * o roteiro navega depois para onde quiser.
 */
export async function entrarPeloLink(page: Page, chave: ChaveDaPessoa): Promise<void> {
  soNoServidorFalso('/__duplo/pessoas')
  const pessoa = PESSOAS[chave]
  // Uma página da mesma origem que não carrega o aplicativo: só para o navegador guardar o cookie desta origem.
  await page.goto('/__duplo/pessoas')
  await page.evaluate(([nome, aparelho]) => localStorage.setItem(nome, aparelho), [CHAVE_DO_APARELHO, pessoa.aparelhoConfiavel] as const)
  const { token } = await pedirLinkDeEntrada(chave)
  const status = await page.evaluate(
    async ({ token, deviceId }) =>
      (
        await fetch('/api/v1/auth/link/confirm', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ token, deviceId }),
        })
      ).status,
    { token, deviceId: pessoa.aparelhoConfiavel },
  )
  if (status !== 204) throw new Error(`Abrir o link deu ${status} (esperado 204 com o aparelho confiável)`)
}
