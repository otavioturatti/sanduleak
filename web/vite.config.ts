import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// As portas vêm do ambiente para vários agentes rodarem o front e o servidor falso ao mesmo tempo.
const portaDoFront = Number(process.env.PORTA_FRONT ?? 5173)
const portaDoDuplo = Number(process.env.PORTA_DUPLO ?? 8180)
const backReal = process.env.SANDULEAK_API
const duplo = `http://127.0.0.1:${portaDoDuplo}`

export default defineConfig({
  plugins: [react()],
  server: {
    port: portaDoFront,
    strictPort: true,
    proxy: {
      '/api': { target: backReal ?? duplo, changeOrigin: false },
      // Só com o servidor falso: as rotas de controle dele (entrar como uma pessoa, criar um laudo pronto) pela
      // mesma origem do front, para o cookie da sessão ficar no navegador. Ver duplo/LEIA.md.
      ...(backReal === undefined ? { '/__duplo': { target: duplo, changeOrigin: false } } : {}),
    },
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.{ts,tsx}', 'contrato/**/*.test.ts', 'duplo/**/*.test.ts'],
  },
})
