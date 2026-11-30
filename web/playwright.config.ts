// Testes de ponta a ponta: o front de verdade no Chrome do sistema, contra o servidor falso do back.
// Para rodar contra o back real, suba a pilha com ambiente/compose.front.yaml e use E2E_BACK_REAL=1 (aí o servidor
// falso não sobe e o Vite aponta para SANDULEAK_API, padrão http://localhost:8080). O back só aceita a origem
// http://localhost:5173: com o back real, a porta do front é essa. Os roteiros que dependem do servidor falso pulam.
//
// O Playwright sobe os próprios servidores e não usa um que já esteja de pé nas mesmas portas: um duplo de outra
// janela (o aplicativo aberto, outro agente) teria outro estado, e os roteiros o reiniciariam. Com a porta ocupada,
// ele para e avisa: use outras portas (PORTA_FRONT, PORTA_DUPLO) ou, de propósito, E2E_REUSAR=1.
//
// Uso, de dentro de web/:  npx playwright test             (as duas telas)
//                          npx playwright test --project=telefone
import { defineConfig } from '@playwright/test'

const backReal = process.env.E2E_BACK_REAL === '1'
const reusar = process.env.E2E_REUSAR === '1'
// As portas vêm do ambiente para vários agentes rodarem ao mesmo tempo; os dois servidores leem as mesmas variáveis.
const portaDoFront = process.env.PORTA_FRONT ?? '5173'
const portaDoDuplo = process.env.PORTA_DUPLO ?? '8180'
const portas = { PORTA_FRONT: portaDoFront, PORTA_DUPLO: portaDoDuplo }
const backDeVerdade = process.env.SANDULEAK_API ?? 'http://localhost:8080'

export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.spec.ts',
  outputDir: './test-results',
  fullyParallel: false,
  // O servidor falso guarda estado: um teste por vez, cada um reinicia o estado que precisa.
  workers: 1,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [['list'], ['html', { open: 'never', outputFolder: './playwright-report' }]],
  use: {
    baseURL: `http://localhost:${portaDoFront}`,
    channel: 'chrome',
    locale: 'pt-BR',
    timezoneId: 'America/Sao_Paulo',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'computador', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'telefone', use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
  ],
  webServer: [
    ...(backReal
      ? []
      : [
          {
            command: 'npm run duplo',
            url: `http://127.0.0.1:${portaDoDuplo}/__duplo/estado`,
            reuseExistingServer: reusar,
            timeout: 30_000,
            env: portas,
          },
        ]),
    {
      command: 'npm run dev',
      url: `http://localhost:${portaDoFront}`,
      reuseExistingServer: reusar,
      timeout: 60_000,
      env: backReal ? { ...portas, SANDULEAK_API: backDeVerdade } : portas,
    },
  ],
})
