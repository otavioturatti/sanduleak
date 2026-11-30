// Confere o contrato do front contra o código do back, lido direto do git (sem precisar da pasta do back).
// O contrato foi tirado do código da branch do back; este script acusa quando os dois se afastam.
//
// O que confere:
//   1. cada código de erro e o status dele (todas as chamadas a Problems.Of em backend/src);
//   2. cada rota de ROTAS existe no back com o mesmo método, e rota marcada "lacuna" ainda não existe;
//   3. os estados do documento, e que os que ficam fora do contrato (STATUS_QUE_NAO_CHEGA) continuam sem chegar;
//   4. se algum arquivo do back de onde saiu um esquema mudou desde a última conferência (fonte.json).
//
// Uso, de dentro de web/:
//   node contrato/conferir-fonte.mjs               confere
//   node contrato/conferir-fonte.mjs --atualizar   regrava fonte.json com o estado de hoje do back
//                                                  (só depois de rever os esquemas dos arquivos que mudaram)
// Outra branch: SANDULEAK_BACK=origin/outra node contrato/conferir-fonte.mjs
//
// Sem a branch do back no clone (git fetch ainda não rodou), o script avisa e sai sem falhar.
import { execFileSync } from 'node:child_process'
import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { ERROS, STATUS_DO_DOCUMENTO, STATUS_QUE_NAO_CHEGA } from './codigos.ts'
import { ROTAS } from './rotas.ts'

const RAMO = process.env.SANDULEAK_BACK ?? 'origin/kristina'
const FONTE = fileURLToPath(new URL('./fonte.json', import.meta.url))
const AQUI = fileURLToPath(new URL('.', import.meta.url))
const MODULOS = 'backend/src/Sanduleak.Core/Modules'

// Arquivos do back de onde saíram os esquemas, os códigos e as regras que o front espelha.
// Mudou um deles: reveja o que foi tirado dele antes de rodar com --atualizar.
const ARQUIVOS = [
  'backend/src/Sanduleak.Core/Shared/Problems.cs',
  'backend/src/Sanduleak.Api/Program.cs',
  'backend/src/Sanduleak.Api/Seguranca/OriginCheckMiddleware.cs',
  `${MODULOS}/Access/AccessEndpoints.cs`,
  `${MODULOS}/Access/Contracts/AccessContracts.cs`,
  `${MODULOS}/Access/Policy/PermissionMatrix.cs`,
  `${MODULOS}/Alerts/Alertas.cs`,
  `${MODULOS}/Alerts/AlertsEndpoints.cs`,
  `${MODULOS}/Children/ChildrenEndpoints.cs`,
  `${MODULOS}/Children/BondProofs.cs`,
  `${MODULOS}/Children/CriarHistorico/CriarHistorico.cs`,
  `${MODULOS}/Children/MinhasCriancas/MinhasCriancas.cs`,
  `${MODULOS}/Children/SobreACrianca/SobreACrianca.cs`,
  `${MODULOS}/Documents/DocumentsEndpoints.cs`,
  `${MODULOS}/Documents/DocumentStateMachine.cs`,
  `${MODULOS}/Documents/Contracts/DocumentStatus.cs`,
  `${MODULOS}/Documents/Contracts/FamilyValidation.cs`,
  `${MODULOS}/Documents/Consultar/ConsultarDocumento.cs`,
  `${MODULOS}/Documents/Descartar/DescartarDocumento.cs`,
  `${MODULOS}/Documents/Enviar/EnviarDocumento.cs`,
  `${MODULOS}/Documents/Manual/RegistrarManual.cs`,
  `${MODULOS}/Documents/Paginas/PaginaDoDocumento.cs`,
  `${MODULOS}/Documents/Validar/ValidarDocumento.cs`,
  `${MODULOS}/Downloads/DownloadsEndpoints.cs`,
  `${MODULOS}/Downloads/CopiaLimpa/BaixarCopiaLimpa.cs`,
  `${MODULOS}/Downloads/LinhaDoTempoPdf/BaixarLinhaDoTempo.cs`,
  `${MODULOS}/Exams/ExamsEndpoints.cs`,
  `${MODULOS}/Exams/Contracts/ConfirmationPolicy.cs`,
  `${MODULOS}/Exams/ConfirmarPagina/ConfirmarPagina.cs`,
  `${MODULOS}/Exams/Decidir/DecidirLeitura.cs`,
  `${MODULOS}/Exams/Exames/ExamesDaCrianca.cs`,
  `${MODULOS}/Exams/Leituras/LeiturasDoDocumento.cs`,
  `${MODULOS}/Exams/Serie/SerieDoExame.cs`,
  `${MODULOS}/Identity/IdentityEndpoints.cs`,
  `${MODULOS}/Identity/CodigoDoDia/CodigoDoDia.cs`,
  `${MODULOS}/Identity/ConfirmarAparelho/ConfirmarAparelho.cs`,
  `${MODULOS}/Identity/ConfirmarLink/ConfirmarLink.cs`,
  `${MODULOS}/Identity/PedirLink/PedirLink.cs`,
  `${MODULOS}/Identity/QuemSouEu/QuemSouEu.cs`,
  `${MODULOS}/Identity/SessionIssuer.cs`,
  `${MODULOS}/Identity/Contracts/RequireStrongAuth.cs`,
  `${MODULOS}/Ingestion/Contracts/IngestionContracts.cs`,
  `${MODULOS}/School/SchoolEndpoints.cs`,
  `${MODULOS}/School/Observacoes/EscreverObservacao.cs`,
  `${MODULOS}/School/VisaoEssencial/VisaoEssencial.cs`,
  `${MODULOS}/Timeline/TimelineEndpoints.cs`,
  `${MODULOS}/Timeline/Registros/LinhaDoTempo.cs`,
]

/** Roda o git na raiz do repositório. Devolve null quando o git sai com erro (ref que não existe, grep sem achado). */
function git(...argumentos) {
  try {
    return execFileSync('git', argumentos, { cwd: AQUI, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 }).trimEnd()
  } catch {
    return null
  }
}

/** Linhas do back que casam com a expressão: [{ arquivo, linha, texto }]. */
function procurar(expressao, pasta = 'backend/src') {
  const raiz = git('rev-parse', '--show-toplevel')
  const saida = execGitNaRaiz(raiz, ['grep', '-n', '-E', expressao, RAMO, '--', pasta])
  if (saida === null) return []
  return saida.split('\n').flatMap((bruta) => {
    // Formato: <ramo>:<arquivo>:<linha>:<texto>. O ramo e o arquivo não têm dois-pontos.
    const partes = /^[^:]+:([^:]+):(\d+):(.*)$/.exec(bruta)
    return partes ? [{ arquivo: partes[1], linha: Number(partes[2]), texto: partes[3] }] : []
  })
}

function execGitNaRaiz(raiz, argumentos) {
  try {
    return execFileSync('git', argumentos, { cwd: raiz, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 }).trimEnd()
  } catch {
    return null
  }
}

const problemas = []
const avisos = []
const contagem = { erros: 0, rotasDoBack: 0 }

// ---------------------------------------------------------------------------------------------------------

if (git('rev-parse', '--verify', '--quiet', `${RAMO}^{commit}`) === null) {
  console.log(`Sem a branch ${RAMO} neste clone: a conferência contra o back não rodou. Rode "git fetch origin".`)
  process.exit(0)
}
const commit = git('rev-parse', '--short', RAMO)

// 1. Códigos de erro ---------------------------------------------------------------------------------------

{
  const chamadas = procurar('Problems\\.Of\\(')
  const comLiteral = /Problems\.Of\(\s*StatusCodes\.Status(\d{3})\w*,\s*"([a-z_]+)"/
  const doBack = new Map()
  for (const chamada of chamadas) {
    // A própria definição do método não é uma chamada.
    if (/static IResult Of\(/.test(chamada.texto)) continue
    const achado = comLiteral.exec(chamada.texto)
    if (!achado) {
      problemas.push(`Código de erro que não é texto fixo em ${chamada.arquivo}:${chamada.linha}. Confira à mão.`)
      continue
    }
    const [, status, codigo] = achado
    const anterior = doBack.get(codigo)
    if (anterior !== undefined && anterior !== Number(status)) {
      problemas.push(`O back devolve "${codigo}" com dois status (${anterior} e ${status}): o contrato guarda um só.`)
    }
    doBack.set(codigo, Number(status))
  }
  if (doBack.size === 0) problemas.push('Não achei nenhuma chamada a Problems.Of no back: a busca falhou ou o back mudou de forma.')
  contagem.erros = doBack.size + 1
  // O 404 sai de Problems.NotFound, que chama Of por dentro.
  doBack.set('nao_encontrado', 404)

  for (const [codigo, status] of doBack) {
    if (!Object.hasOwn(ERROS, codigo)) problemas.push(`O back devolve o erro "${codigo}" (${status}) e o contrato não tem.`)
    else if (ERROS[codigo] !== status) problemas.push(`Erro "${codigo}": o back usa ${status}, o contrato diz ${ERROS[codigo]}.`)
  }
  for (const codigo of Object.keys(ERROS)) {
    if (!doBack.has(codigo)) problemas.push(`O contrato tem o erro "${codigo}" e o back não devolve mais.`)
  }
}

// 2. Rotas -------------------------------------------------------------------------------------------------

{
  // Caminho sem nome de parâmetro: o front chama de {exameId} o que o back chama de {code}.
  const semNomes = (caminho) => caminho.replace(/\{[^}]*\}/g, '{}')
  const grupos = new Map()
  for (const grupo of procurar('\\.MapGroup\\(')) {
    const achado = /(?:var\s+)?(\w+)\s*=\s*\w+\.MapGroup\("([^"]*)"\)/.exec(grupo.texto)
    if (achado) grupos.set(`${grupo.arquivo}#${achado[1]}`, achado[2])
  }
  const doBack = new Set()
  for (const rota of procurar('\\.Map(Get|Post|Put|Patch|Delete)\\(')) {
    const achado = /(\w+)\.Map(Get|Post|Put|Patch|Delete)\("([^"]*)"/.exec(rota.texto)
    if (!achado) {
      problemas.push(`Rota com caminho que não é texto fixo em ${rota.arquivo}:${rota.linha}. Confira à mão.`)
      continue
    }
    const [, quem, metodo, caminho] = achado
    const prefixo = quem === 'api' ? '' : grupos.get(`${rota.arquivo}#${quem}`)
    if (prefixo === undefined) {
      problemas.push(`Não achei o grupo "${quem}" da rota em ${rota.arquivo}:${rota.linha}. Confira à mão.`)
      continue
    }
    // "/api/v1" é o grupo raiz em Program.cs e fica de fora, como em ROTAS.
    if (prefixo === '/api/v1') continue
    doBack.add(`${metodo.toUpperCase()} ${semNomes(prefixo + caminho)}`)
  }
  if (doBack.size === 0) problemas.push('Não achei nenhuma rota no back: a busca falhou ou o back mudou de forma.')
  contagem.rotasDoBack = doBack.size

  for (const [nome, rota] of Object.entries(ROTAS)) {
    const chave = `${rota.metodo} ${semNomes(rota.caminho)}`
    const existe = doBack.has(chave)
    if (rota.lacuna && existe) avisos.push(`A rota "${nome}" (${chave}) já existe no back: tire a marca "lacuna" em rotas.ts.`)
    if (!rota.lacuna && !existe) problemas.push(`A rota "${nome}" (${rota.metodo} ${rota.caminho}) não existe no back.`)
  }
}

// 3. Estados do documento ----------------------------------------------------------------------------------
// Os de STATUS_QUE_NAO_CHEGA existem no back e nunca chegam ao front (ver codigos.ts): não faltam no contrato.

{
  const arquivo = `${MODULOS}/Documents/Contracts/DocumentStatus.cs`
  const texto = execGitNaRaiz(git('rev-parse', '--show-toplevel'), ['show', `${RAMO}:${arquivo}`])
  if (texto === null) {
    problemas.push(`Não achei ${arquivo} em ${RAMO}.`)
  } else {
    const doBack = new Set([...texto.matchAll(/"([a-z_]+)"/g)].map((achado) => achado[1]))
    for (const estado of doBack) {
      if (!STATUS_DO_DOCUMENTO.includes(estado) && !STATUS_QUE_NAO_CHEGA.includes(estado)) {
        problemas.push(`O back tem o estado de documento "${estado}" e o contrato não.`)
      }
    }
    for (const estado of [...STATUS_DO_DOCUMENTO, ...STATUS_QUE_NAO_CHEGA]) {
      if (!doBack.has(estado)) problemas.push(`O contrato tem o estado de documento "${estado}" e o back não.`)
    }
  }

  // "descartado" só fica fora do contrato porque nenhuma resposta o traz: o GET do documento e as leituras devolvem
  // 404 para ele, e a linha do tempo escolhe os estados um por um, sem ele. Se uma dessas guardas sumir, o estado passa
  // a chegar ao front (e a validação estrita derrubaria a tela): o contrato precisa dele.
  const raiz = git('rev-parse', '--show-toplevel')
  const guardas = [
    [`${MODULOS}/Documents/Consultar/ConsultarDocumento.cs`, /!=\s*"descartado"/, 'o GET do documento devolve 404 para ele'],
    [`${MODULOS}/Exams/Leituras/LeiturasDoDocumento.cs`, /==\s*"descartado"/, 'as leituras devolvem 404 para ele'],
  ]
  for (const [arquivo, guarda, porque] of guardas) {
    const codigo = execGitNaRaiz(raiz, ['show', `${RAMO}:${arquivo}`])
    if (codigo === null || !guarda.test(codigo)) {
      problemas.push(`Não achei em ${arquivo} a guarda pela qual ${porque}: "descartado" pode estar chegando ao front.`)
    }
  }
  const linha = execGitNaRaiz(raiz, ['show', `${RAMO}:${MODULOS}/Timeline/Registros/LinhaDoTempo.cs`])
  if (linha === null || linha.includes('descartado')) {
    problemas.push('A linha do tempo do back passou a falar de "descartado": confira se o estado chega ao front.')
  }
}

// 4. Arquivos de origem ------------------------------------------------------------------------------------

{
  const raiz = git('rev-parse', '--show-toplevel')
  const atuais = {}
  for (const arquivo of ARQUIVOS) {
    const marca = execGitNaRaiz(raiz, ['rev-parse', '--verify', '--quiet', `${RAMO}:${arquivo}`])
    if (marca === null) problemas.push(`O arquivo ${arquivo} não existe mais em ${RAMO}. Reveja o que saiu dele.`)
    else atuais[arquivo] = marca
  }

  if (process.argv.includes('--atualizar')) {
    writeFileSync(FONTE, JSON.stringify({ ramo: RAMO, commit, arquivos: atuais }, null, 2) + '\n', 'utf8')
    console.log(`fonte.json regravado com ${Object.keys(atuais).length} arquivos de ${RAMO} em ${commit}.`)
  } else {
    let guardado = null
    try {
      guardado = JSON.parse(readFileSync(FONTE, 'utf8'))
    } catch {
      problemas.push('Falta contrato/fonte.json. Rode: node contrato/conferir-fonte.mjs --atualizar')
    }
    if (guardado !== null) {
      for (const [arquivo, marca] of Object.entries(atuais)) {
        const antes = guardado.arquivos?.[arquivo]
        if (antes === undefined) problemas.push(`Arquivo novo na lista, ainda sem marca em fonte.json: ${arquivo}.`)
        else if (antes !== marca) {
          problemas.push(`Mudou no back desde ${guardado.commit}: ${arquivo}. Reveja o contrato e rode com --atualizar.`)
        }
      }
    }
  }
}

// ---------------------------------------------------------------------------------------------------------

for (const aviso of avisos) console.log(`Aviso: ${aviso}`)
if (problemas.length > 0) {
  console.error(`O contrato e o back (${RAMO} em ${commit}) não batem em ${problemas.length} ponto(s):`)
  for (const problema of problemas) console.error(`- ${problema}`)
  process.exit(1)
}
const rotasDoFront = Object.values(ROTAS).filter((rota) => !rota.lacuna).length
console.log(
  `Contrato confere com o back (${RAMO} em ${commit}): ${contagem.erros} códigos de erro, ` +
    `${rotasDoFront} rotas do front achadas entre as ${contagem.rotasDoBack} do back, ` +
    `${STATUS_DO_DOCUMENTO.length} estados do documento e ${ARQUIVOS.length} arquivos de origem sem mudança.`,
)
