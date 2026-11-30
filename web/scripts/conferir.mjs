// Roda as conferências do front em sequência e para na primeira que falhar.
// Uso: `npm run conferir`. Para acrescentar uma conferência, ponha o nome do script do npm na lista.
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

// O contrato (conferir-fonte) lê o back pelo git, fora desta pasta: vem por último.
const PASSOS = ['tipos', 'test', 'conferir-texto', 'conferir-regras', 'conferir-marca', 'conferir-fonte']

const RAIZ = fileURLToPath(new URL('..', import.meta.url))

for (const passo of PASSOS) {
  console.log(`\n> npm run ${passo}`)
  // Comando inteiro numa string, com shell: no Windows o npm é um .cmd e só roda por um shell.
  const resultado = spawnSync(`npm run ${passo}`, { cwd: RAIZ, stdio: 'inherit', shell: true })
  const codigo = resultado.error ? 1 : (resultado.status ?? 1)
  if (codigo !== 0) {
    if (resultado.error) console.error(resultado.error.message)
    console.error(`\nFalhou em "${passo}" (código ${codigo}). Os passos seguintes não rodaram.`)
    process.exit(codigo)
  }
}

console.log(`\nTudo certo: ${PASSOS.join(', ')}.`)
