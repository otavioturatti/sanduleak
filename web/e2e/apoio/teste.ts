// O `test` de todos os roteiros de ponta a ponta. Acrescenta três guardas a cada teste:
// - falha se a página escrever erro no console ou lançar erro de script;
// - falha se a página pedir qualquer coisa fora da própria origem (o front não usa CDN nem serviço externo);
// - roda o axe (acessibilidade) quando o roteiro chama `semProblemaDeAcessibilidade`.
import AxeBuilder from '@axe-core/playwright'
import { test as base, expect, type Page } from '@playwright/test'

interface Guardas {
  /** Erros vistos até agora. O teste falha no fim se houver algum. */
  errosDaPagina: string[]
  semProblemaDeAcessibilidade: (pagina?: Page) => Promise<void>
}

export const test = base.extend<Guardas>({
  errosDaPagina: [
    async ({ page, baseURL }, usar) => {
      const erros: string[] = []
      const origem = new URL(baseURL ?? 'http://localhost:5173').origin
      page.on('console', (mensagem) => {
        if (mensagem.type() !== 'error') return
        // O Chrome escreve isto sozinho para toda resposta 4xx ou 5xx. Status de erro é situação que a tela
        // trata (401 antes de entrar, 404 de rota que o back ainda não tem), não defeito do script.
        // Falha de rede (net::ERR_...) continua contando como erro.
        if (/^Failed to load resource: the server responded with a status of \d{3}/.test(mensagem.text())) return
        erros.push(`console: ${mensagem.text()}`)
      })
      page.on('pageerror', (erro) => erros.push(`script: ${erro.message}`))
      await page.route('**/*', (rota) => {
        const url = rota.request().url()
        if (url.startsWith(origem) || url.startsWith('data:') || url.startsWith('blob:')) return rota.continue()
        erros.push(`pedido para fora da origem: ${url}`)
        return rota.abort()
      })
      await usar(erros)
      expect(erros, 'erros na página durante o teste').toEqual([])
    },
    { auto: true },
  ],

  semProblemaDeAcessibilidade: async ({ page }, usar) => {
    await usar(async (pagina = page) => {
      const resultado = await new AxeBuilder({ page: pagina }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
      // Com o alvo de cada nó, para achar o elemento sem rodar de novo.
      const problemas = resultado.violations.map((v) => `${v.id} (${v.nodes.length}): ${v.help} [${v.nodes.map((n) => `${n.target.join(' ')}: ${n.failureSummary ?? ''}`.replace(/\s+/g, ' ')).join(' | ')}]`)
      expect(problemas, 'problemas de acessibilidade apontados pelo axe').toEqual([])
    })
  },
})

export { expect }
