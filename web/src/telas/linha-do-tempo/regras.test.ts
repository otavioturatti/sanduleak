import { describe, expect, it } from 'vitest'
import type { QuemConferiu, QuemEnviou, Registro } from '../../api/modelos.ts'
import {
  acaoDoRegistroAberto,
  acaoDoRegistroDaVez,
  agruparPorAno,
  constelacaoFiltra,
  cursorAoAbrir,
  dataNoFio,
  destinoDoRegistro,
  esperaQuemOlha,
  filtrar,
  fraseDaEspera,
  historicoLongo,
  horaDe,
  lerCartaoGuardado,
  metaDoRegistro,
  metaDoRegistroDaVez,
  mostraMiniatura,
  olharDe,
  quemConferiuNoRegistro,
  registroDaVez,
  selosNaLinha,
  situacaoDoRegistroDaVez,
  textoDoCabecalho,
  tituloCurto,
  tituloDoRecusado,
  type DocumentoDoRegistro,
  type Olhar,
  type PedacoDaMeta,
} from './regras.ts'

const HOJE = '2026-11-27'
const medica: Olhar = olharDe({ papel: 'profissional', nivel: 'tudo' }, HOJE)
const familia: Olhar = olharDe({ papel: 'responsavel', nivel: null }, HOJE)
const essencial: Olhar = olharDe({ papel: 'profissional', nivel: 'essencial' }, HOJE)

const voce: QuemEnviou = { id: 'u2', nome: 'Dra. Iolanda Ferraz Quintal', ehVoce: true, verificado: true, grupo: 'saude' }
const aFamilia: QuemEnviou = { id: 'u1', nome: null, ehVoce: false, verificado: false, grupo: 'familia' }
const taissa: QuemEnviou = { id: 'u3', nome: 'Taíssa Moreira Valente', ehVoce: false, verificado: false, grupo: 'saude' }

function conferencia(parcial: Partial<QuemConferiu>): QuemConferiu {
  return { id: 'u1', nome: null, grupo: 'familia', ehVoce: false, verificado: false, em: '2023-10-19T12:10:00Z', ...parcial }
}

function registro(parcial: Partial<Registro> & { documentId: string }): Registro {
  return {
    tipo: 'laudo',
    titulo: 'Laudo de exames, Laboratório Quelvara',
    situacao: 'conferido',
    dataDoDocumento: '2024-03-19',
    enviadoEm: '2026-11-27T15:00:00Z',
    dataNoFio: '2024-03-19',
    laboratorio: 'Laboratório Quelvara',
    enviadoPor: voce,
    origem: 'profissional',
    selos: [],
    valoresAConferir: null,
    podeConferir: false,
    podeConferirTambem: false,
    esperaPorVoce: false,
    podeEsperarPorVoce: false,
    podeAbrir: true,
    podeBaixar: true,
    miniatura: 'data:image/png;base64,AAAA',
    recusa: null,
    conferidoPor: [],
    semConferenciaDoMedico: false,
    ...parcial,
  }
}

/** A meta em texto corrido, como o telefone mostra (a quebra vira espaço). */
function texto(pedacos: PedacoDaMeta[]): string {
  return pedacos
    .map((p) => (typeof p === 'string' ? p : 'quebra' in p ? ' ' : p.selo === 'verificado' ? 'verificado' : 'não verificado'))
    .join('')
}

// A lista de cheia-c, pela data do documento.
const fono = registro({
  documentId: 'fono',
  tipo: 'manual',
  titulo: 'Relatório de fonoaudiologia',
  situacao: 'manual',
  dataDoDocumento: '2025-09-05',
  dataNoFio: '2025-09-05',
  enviadoEm: '2025-09-09T14:00:00Z',
  laboratorio: null,
  enviadoPor: taissa,
  podeAbrir: false,
  podeBaixar: false,
  miniatura: null,
})
const lumeral = registro({ documentId: 'lumeral', dataNoFio: '2024-08-12', dataDoDocumento: '2024-08-12', enviadoEm: '2026-11-26T12:50:00Z' })
const deHoje = registro({
  documentId: 'hoje',
  situacao: 'aguardando',
  valoresAConferir: 2,
  podeConferir: true,
  esperaPorVoce: true,
})
const deOutubro = registro({
  documentId: 'outubro',
  dataNoFio: '2023-10-17',
  dataDoDocumento: '2023-10-17',
  enviadoEm: '2023-10-18T15:00:00Z',
  enviadoPor: aFamilia,
  origem: 'familia',
  podeConferirTambem: true,
  esperaPorVoce: true,
  semConferenciaDoMedico: true,
  conferidoPor: [conferencia({})],
})
const deAbril = registro({
  documentId: 'abril',
  dataNoFio: '2023-04-11',
  dataDoDocumento: '2023-04-11',
  enviadoEm: '2023-04-12T15:00:00Z',
  enviadoPor: aFamilia,
  origem: 'familia',
  conferidoPor: [conferencia({}), conferencia({ id: 'u2', nome: 'Dra. Iolanda Ferraz Quintal', grupo: 'saude', ehVoce: true })],
})
const cheia = [fono, lumeral, deHoje, deOutubro, deAbril]

describe('o registro da vez', () => {
  it('é o primeiro da lista que espera quem olha: um ponto aceso só', () => {
    expect(registroDaVez(cheia)?.documentId).toBe('hoje')
  })

  it('sem nada esperando, não há registro da vez', () => {
    expect(registroDaVez([fono, lumeral, deAbril])).toBeNull()
  })

  it('o documento sem leitura que quem olha enviou espera o registro à mão dela', () => {
    const semLeitura = registro({ documentId: 'sl', situacao: 'sem_leitura' })
    expect(registroDaVez([fono, semLeitura])?.documentId).toBe('sl')
    expect(acaoDoRegistroDaVez(semLeitura)).toBe('Registrar à mão')
  })

  it('só conta o que quem olha pode resolver: o back diz "pode conferir" também no laudo já conferido', () => {
    const conferidoComPode = registro({ documentId: 'cp', podeConferir: true, esperaPorVoce: true })
    const daFamiliaAguardando = registro({ ...deOutubro, documentId: 'fa', situacao: 'aguardando', esperaPorVoce: false })
    expect(esperaQuemOlha(conferidoComPode)).toBe(false)
    expect(esperaQuemOlha(daFamiliaAguardando)).toBe(false)
    expect(registroDaVez([conferidoComPode, daFamiliaAguardando, fono])).toBeNull()
    expect(fraseDaEspera([conferidoComPode, daFamiliaAguardando], medica)).toBeNull()
  })
})

describe('o laudo recusado', () => {
  // Estado final: o back não deixa descartar. Ele fica no lugar dele, sem tomar o ponto aceso nem o botão principal.
  const recusado = registro({
    documentId: 'rec',
    situacao: 'recusado',
    dataDoDocumento: null,
    dataNoFio: '2026-08-02',
    enviadoEm: '2026-08-02T13:00:00Z',
    recusa: 'senha_de_abertura',
    miniatura: null,
  })

  it('nunca é o registro da vez, nem quando é o mais recente', () => {
    expect(registroDaVez([recusado, ...cheia])?.documentId).toBe('hoje')
    expect(registroDaVez([recusado, fono, lumeral])).toBeNull()
  })

  it('não conta como coisa esperando por quem olha', () => {
    expect(esperaQuemOlha(recusado)).toBe(false)
    expect(fraseDaEspera([recusado, deHoje], medica)?.links.map((l) => l.documentId)).toEqual(['hoje'])
    expect(fraseDaEspera([recusado], medica)).toBeNull()
  })

  it('leva o selo, diz que só quem enviou vê e oferece mandar outro arquivo', () => {
    expect(selosNaLinha(recusado)).toEqual(['recusado'])
    expect(texto(metaDoRegistro(recusado, medica))).toBe('Enviado por você em 02/08/2026. Só você vê este registro.')
    expect(tituloDoRecusado(recusado, medica)).toBe('O PDF que você enviou em 02/08/2026 não entrou')
    expect(acaoDoRegistroDaVez(recusado)).toBe('Enviar outro arquivo')
    expect(mostraMiniatura(recusado)).toBe(false)
  })

  it('o título leva à tela do envio, que mostra a recusa', () => {
    expect(destinoDoRegistro(recusado, 'c1')).toBe('/c/c1/laudo/rec')
  })
})

describe('com o back de hoje', () => {
  it('o item aguardando sem dono conhecido vira "Abrir para conferir", por tentativa', () => {
    const semDono = registro({
      documentId: 'sem-dono',
      titulo: 'Documento enviado',
      situacao: 'aguardando',
      enviadoPor: { id: null, nome: null, ehVoce: false, verificado: false, grupo: null },
      origem: null,
      podeConferir: true,
      esperaPorVoce: false,
      podeAbrir: false,
      miniatura: null,
    })
    expect(registroDaVez([fono, semDono])?.documentId).toBe('sem-dono')
    expect(acaoDoRegistroDaVez(semDono)).toBe('Abrir para conferir')
    expect(situacaoDoRegistroDaVez(semDono)).toBe('')
    expect(destinoDoRegistro(semDono, 'c1')).toBe('/c/c1/laudo/sem-dono')
    expect(metaDoRegistroDaVez(semDono, medica)).toMatch(/^Ainda ninguém confirmou/)
  })

  it('sem nome nem lado, a meta diz só o selo de quem enviou', () => {
    const anonimo: QuemEnviou = { id: 'u9', nome: null, ehVoce: false, verificado: true, grupo: null }
    expect(texto(metaDoRegistro(registro({ documentId: 'a', enviadoPor: anonimo, origem: null }), medica))).toBe('Quem enviou tem selo verificado.')
    expect(texto(metaDoRegistro(registro({ ...fono, enviadoPor: { ...anonimo, verificado: false } }), medica))).toBe(
      'Data do documento: 05/09/2025, informada por quem registrou.',
    )
  })
})

describe('a linha do que espera', () => {
  it('médica: o laudo dela de hoje e o da família de 17/10/2023', () => {
    expect(fraseDaEspera([deHoje, deOutubro], medica)).toEqual({
      titulo: '2 laudos esperam você conferir',
      curto: '2 laudos esperam você',
      links: [
        { documentId: 'hoje', texto: 'o que você enviou hoje' },
        { documentId: 'outubro', texto: 'um da família, de 17/10/2023' },
      ],
    })
  })

  it('só laudos da família: "esperam você conferir também"', () => {
    const daFamiliaHoje = registro({ ...deOutubro, documentId: 'fam-hoje', enviadoEm: '2026-11-27T13:00:00Z', dataNoFio: '2024-03-19' })
    expect(fraseDaEspera([daFamiliaHoje, deOutubro], medica)).toEqual({
      titulo: '2 laudos da família esperam você conferir também',
      curto: '2 laudos esperam você',
      links: [
        { documentId: 'fam-hoje', texto: 'o enviado hoje' },
        { documentId: 'outubro', texto: 'o de 17/10/2023' },
      ],
    })
  })

  it('um só, enviado em outro dia', () => {
    const antigo = registro({ ...deHoje, enviadoEm: '2026-11-20T15:00:00Z' })
    expect(fraseDaEspera([antigo], familia)?.titulo).toBe('1 laudo espera você conferir')
    expect(fraseDaEspera([antigo], familia)?.links[0]?.texto).toBe('o que você enviou em 20/11/2026')
  })

  it('nada esperando: sem linha', () => {
    expect(fraseDaEspera([], medica)).toBeNull()
  })

  it('o back não diz se a leitura terminou: conta, sem dizer que espera você conferir', () => {
    // Os dois backs vivos: o laudo de quem olha aguarda, ela pode conferir, e não se sabe se a leitura terminou.
    const talvez = registro({ ...deHoje, documentId: 'tv', esperaPorVoce: false, podeEsperarPorVoce: true, valoresAConferir: null })
    expect(fraseDaEspera([fono, talvez, lumeral], medica)).toEqual({
      titulo: '1 laudo seu ainda não foi confirmado',
      curto: '1 laudo seu a confirmar',
      links: [{ documentId: 'tv', texto: 'o que você enviou hoje' }],
    })
    // Com um certo e um sem certeza, a frase é a que vale para os dois.
    const outro = registro({ ...talvez, documentId: 'tv2', enviadoEm: '2026-11-20T15:00:00Z' })
    expect(fraseDaEspera([talvez, outro], medica)?.titulo).toBe('2 laudos seus ainda não foram confirmados')
    expect(fraseDaEspera([deHoje, talvez], medica)?.titulo).toBe('2 laudos seus ainda não foram confirmados')
    expect(fraseDaEspera([deHoje, talvez], medica)?.curto).toBe('2 laudos seus a confirmar')
  })

  it('"talvez espere" só vale com o laudo aguardando: o recusado e o conferido continuam fora', () => {
    const recusadoTalvez = registro({ documentId: 'rt', situacao: 'recusado', podeEsperarPorVoce: true, recusa: 'nao_abriu' })
    const conferidoTalvez = registro({ documentId: 'ct', podeEsperarPorVoce: true })
    expect(fraseDaEspera([recusadoTalvez, conferidoTalvez], medica)).toBeNull()
  })
})

describe('o laudo que a família enviou e conferiu (rodada 3: o selo espera o médico só se foi o médico que enviou)', () => {
  const daMae = registro({ ...deOutubro, enviadoPor: { ...aFamilia, ehVoce: true }, podeConferirTambem: false, esperaPorVoce: false })

  it('leva "Enviado pela família" e "Conferido" para todo mundo, a própria família inclusive', () => {
    expect(selosNaLinha(deOutubro)).toEqual(['enviado_pela_familia', 'conferido'])
    expect(selosNaLinha(daMae)).toEqual(['enviado_pela_familia', 'conferido'])
    expect(selosNaLinha(deAbril)).toEqual(['enviado_pela_familia', 'conferido'])
  })

  it('o back diz que nenhum médico conferiu: "ainda sem conferência do médico"', () => {
    expect(texto(metaDoRegistro(daMae, familia))).toBe('Enviado por você em 18/10/2023, ainda sem conferência do médico.')
    expect(quemConferiuNoRegistro(daMae)).toBe('conferido pela família, ainda sem conferência do médico')
  })

  it('o back diz que um médico conferiu: diz quem, pela lista', () => {
    expect(texto(metaDoRegistro(deAbril, familia))).toBe('Enviado pela família em 12/04/2023. Conferido pela família e por você.')
    expect(quemConferiuNoRegistro(deAbril)).toBe('conferido pela família e por você')
  })

  it('o back não diz quem conferiu: a tela não afirma nada sobre o médico', () => {
    const semDizer = registro({ ...deAbril, semConferenciaDoMedico: null, conferidoPor: [] })
    expect(texto(metaDoRegistro(semDizer, medica))).toBe('Enviado pela família em 12/04/2023')
    expect(texto(metaDoRegistro(semDizer, familia))).not.toMatch(/profissional|médico/)
    expect(quemConferiuNoRegistro(semDizer)).toBe('conferido pela família')
    expect(selosNaLinha(semDizer)).toEqual(['enviado_pela_familia', 'conferido'])
  })

  it('"falso" sem ninguém da saúde na lista também não inventa um profissional', () => {
    const semNinguem = registro({ ...deAbril, semConferenciaDoMedico: false, conferidoPor: [conferencia({})] })
    expect(texto(metaDoRegistro(semNinguem, medica))).toBe('Enviado pela família em 12/04/2023')
    expect(quemConferiuNoRegistro(semNinguem)).toBe('conferido pela família')
  })

  it('no laudo que espera a médica conferir também, "ainda sem conferência do médico" só quando o back diz', () => {
    expect(metaDoRegistroDaVez(deOutubro, medica)).toBe('Enviado pela família em 18/10/2023, ainda sem conferência do médico.')
    expect(metaDoRegistroDaVez(registro({ ...deOutubro, semConferenciaDoMedico: null }), medica)).toBe('Enviado pela família em 18/10/2023.')
  })
})

describe('o que cada perfil vê', () => {

  it('a meta diz quem enviou e o selo dele, sem nome para a família', () => {
    expect(texto(metaDoRegistro(fono, medica))).toBe('Enviado por Taíssa Moreira Valente, não verificado, em 09/09/2025')
    expect(texto(metaDoRegistro(lumeral, medica))).toBe('Enviado por você em 26/11/2026')
    expect(texto(metaDoRegistro(deOutubro, medica))).toBe('Enviado pela família em 18/10/2023, ainda sem conferência do médico.')
    expect(texto(metaDoRegistro(deAbril, medica))).toBe('Enviado pela família em 12/04/2023. Conferido pela família e por você.')
  })

  it('para a família, o nome de quem conferiu também', () => {
    const daMae = registro({
      ...deAbril,
      enviadoPor: { ...aFamilia, ehVoce: true },
      conferidoPor: [conferencia({}), conferencia({ id: 'u2', nome: 'Dra. Iolanda Ferraz Quintal', grupo: 'saude' })],
    })
    expect(texto(metaDoRegistro(daMae, familia))).toBe(
      'Enviado por você em 12/04/2023. Conferido pela família e por Dra. Iolanda Ferraz Quintal.',
    )
  })

  it('a meta do laudo da vez', () => {
    expect(metaDoRegistroDaVez(deHoje, medica)).toBe('Enviado hoje, 27/11/2026, por você.')
    expect(situacaoDoRegistroDaVez(deHoje)).toBe('O leitor deixou 2 valores para você conferir.')
    expect(acaoDoRegistroDaVez(deHoje)).toBe('Conferir 2 valores')
    expect(acaoDoRegistroDaVez(deOutubro)).toBe('Conferir também')
    expect(metaDoRegistroDaVez(deOutubro, medica)).toBe('Enviado pela família em 18/10/2023, ainda sem conferência do médico.')
  })

  it('o nível essencial: só o que enviou, contado assim', () => {
    expect(textoDoCabecalho({ total: 1, filtrados: 1, grupo: null, temMais: false, ordenada: true, olhar: essencial })).toBe(
      '1 registro, enviado por você',
    )
    expect(constelacaoFiltra(cheia, essencial)).toBe(false)
    expect(constelacaoFiltra(cheia, medica)).toBe(true)
  })

  it('a miniatura só fica no ponto do laudo que quem olha pode abrir', () => {
    expect(mostraMiniatura(lumeral)).toBe(true)
    expect(mostraMiniatura(fono)).toBe(false)
    expect(mostraMiniatura(registro({ documentId: 'x', podeAbrir: false }))).toBe(false)
    expect(mostraMiniatura(registro({ documentId: 'y', situacao: 'recusado' }))).toBe(false)
  })

  it('quem enviou e ainda tem o que fazer volta à tela do envio; o resto abre o registro', () => {
    expect(destinoDoRegistro(deHoje, 'c1')).toBe('/c/c1/laudo/hoje')
    expect(destinoDoRegistro(deOutubro, 'c1')).toBe('/c/c1/laudo/outubro')
    expect(destinoDoRegistro(lumeral, 'c1')).toBe('/c/c1/registro/lumeral')
  })
})

describe('ordem, anos e filtro', () => {
  it('os anos seguem a ordem da lista, um grupo por ano seguido', () => {
    expect(agruparPorAno(cheia).map((g) => [g.ano, g.registros.map((r) => r.documentId)])).toEqual([
      ['2025', ['fono']],
      ['2024', ['lumeral', 'hoje']],
      ['2023', ['outubro', 'abril']],
    ])
  })

  it('o histórico longo ganha os separadores de ano', () => {
    expect(historicoLongo(5, false)).toBe(false)
    expect(historicoLongo(9, false)).toBe(true)
    expect(historicoLongo(3, true)).toBe(true)
  })

  it('a constelação filtra pela origem e diz quantos de quantos', () => {
    expect(filtrar(cheia, 'familia').map((r) => r.documentId)).toEqual(['outubro', 'abril'])
    expect(filtrar(cheia, null)).toHaveLength(5)
    expect(textoDoCabecalho({ total: 5, filtrados: 2, grupo: 'familia', temMais: false, ordenada: true, olhar: medica })).toBe(
      'Só o que a família enviou: 2 de 5 registros',
    )
    expect(textoDoCabecalho({ total: 5, filtrados: 5, grupo: null, temMais: false, ordenada: true, olhar: medica })).toBe(
      '5 registros, pela data do documento',
    )
  })

  it('a data ao lado do fio', () => {
    expect(dataNoFio('2025-09-05')).toEqual({ dia: '05 set', ano: '2025' })
    expect(dataNoFio('2023-10-17')).toEqual({ dia: '17 out', ano: '2023' })
  })

  it('o nome curto do laudo no topo do telefone', () => {
    expect(tituloCurto('Laudo de exames, Lumeral Medicina Diagnóstica', 'Lumeral Medicina Diagnóstica')).toBe('Laudo Lumeral')
    expect(tituloCurto('Laudo de exames, Laboratório Quelvara', 'Laboratório Quelvara de Análises Clínicas')).toBe('Laudo Quelvara')
    expect(tituloCurto('Relatório de fonoaudiologia', null)).toBe('Relatório de fonoaudiologia')
  })
})

describe('o laudo que talvez ainda esteja em leitura, e o já conferido', () => {
  // O back de hoje manda "pode conferir" em toda linha e não manda a situação do documento nem a contagem.
  const semContagem = registro({ ...deHoje, documentId: 'sc', valoresAConferir: null })
  const lendo = registro({ ...deHoje, documentId: 'le', situacao: 'lendo', esperaPorVoce: false, valoresAConferir: null })

  it('sem a contagem, a linha do tempo não pede "Conferir o laudo" nem diz que falta confirmar', () => {
    expect(acaoDoRegistroDaVez(semContagem)).toBe('Abrir o laudo')
    expect(situacaoDoRegistroDaVez(semContagem)).toBe('Ao abrir, você vê se a leitura terminou e o que falta conferir.')
    expect(texto(metaDoRegistro(semContagem, medica))).toBe('Enviado por você em 27/11/2026. Ainda não conferido.')
  })

  it('lido e sem nada em dúvida: "Conferir o laudo" e "Falta você confirmar o laudo"', () => {
    const semDuvida = registro({ ...deHoje, documentId: 'sd', valoresAConferir: 0 })
    expect(acaoDoRegistroDaVez(semDuvida)).toBe('Conferir o laudo')
    expect(situacaoDoRegistroDaVez(semDuvida)).toBe('Falta você confirmar o laudo.')
  })

  it('em leitura: não é o da vez, não espera ninguém, e o título volta à tela do envio', () => {
    expect(registroDaVez([lendo, fono])).toBeNull()
    expect(esperaQuemOlha(lendo)).toBe(false)
    expect(selosNaLinha(lendo)).toEqual(['lendo'])
    expect(destinoDoRegistro(lendo, 'c1')).toBe('/c/c1/laudo/le')
  })

  it('o back da dev diz de quem é, mas não se a leitura terminou: por tentativa, com "por você" e sem pedir conferência', () => {
    const doBackDaDev = registro({ ...deHoje, documentId: 'bd', esperaPorVoce: false, valoresAConferir: null })
    expect(registroDaVez([doBackDaDev, fono])?.documentId).toBe('bd')
    expect(acaoDoRegistroDaVez(doBackDaDev)).toBe('Abrir para conferir')
    expect(metaDoRegistroDaVez(doBackDaDev, medica)).toBe('Enviado hoje, 27/11/2026, por você.')
    expect(situacaoDoRegistroDaVez(doBackDaDev)).toBe('Ao abrir, você vê se a leitura terminou e o que falta conferir.')
    expect(texto(metaDoRegistro(doBackDaDev, medica))).toBe('Enviado por você em 27/11/2026. Ainda não conferido.')
    expect(fraseDaEspera([doBackDaDev], medica)).toBeNull()
    expect(fraseDaEspera([{ ...doBackDaDev, podeEsperarPorVoce: true }], medica)?.titulo).toBe('1 laudo seu ainda não foi confirmado')
    expect(destinoDoRegistro(doBackDaDev, 'c1')).toBe('/c/c1/laudo/bd')
  })

  it('o laudo conferido do próprio abre o registro, mesmo com "pode conferir" do back', () => {
    const conferidoComPode = registro({ documentId: 'cp', podeConferir: true })
    expect(destinoDoRegistro(conferidoComPode, 'c1')).toBe('/c/c1/registro/cp')
  })
})

describe('o que o registro aberto pede', () => {
  const doc = (parcial: Partial<DocumentoDoRegistro>): DocumentoDoRegistro => ({
    status: 'conferido',
    podeConferir: false,
    podeConferirTambem: false,
    enviadoPorVoce: false,
    ...parcial,
  })

  it('a situação do documento manda: laudo em leitura não pede conferência', () => {
    const semContagem = registro({ ...deHoje, valoresAConferir: null })
    expect(acaoDoRegistroAberto(semContagem, doc({ status: 'lendo', podeConferir: true }))).toBeNull()
    expect(acaoDoRegistroAberto(semContagem, doc({ status: 'aguardando_leitura', podeConferir: true }))).toBeNull()
  })

  it('leitura terminada: "Conferir 2 valores", ou "Conferir o laudo" sem a contagem', () => {
    expect(acaoDoRegistroAberto(deHoje, doc({ status: 'aguardando_conferencia', podeConferir: true }))).toBe('Conferir 2 valores')
    const semContagem = registro({ ...deHoje, valoresAConferir: null })
    expect(acaoDoRegistroAberto(semContagem, doc({ status: 'aguardando_conferencia', podeConferir: true }))).toBe('Conferir o laudo')
  })

  it('laudo já conferido não pede "Conferir o laudo", nem fora das páginas carregadas da linha do tempo', () => {
    expect(acaoDoRegistroAberto(registro({ documentId: 'x', podeConferir: true }), doc({ podeConferir: true }))).toBeNull()
    expect(acaoDoRegistroAberto(null, doc({ podeConferir: true }))).toBeNull()
  })

  it('o laudo da família conferido pede "Conferir também" a quem pode', () => {
    expect(acaoDoRegistroAberto(deOutubro, doc({ podeConferirTambem: true }))).toBe('Conferir também')
    expect(acaoDoRegistroAberto(null, doc({ podeConferirTambem: true }))).toBe('Conferir também')
  })

  it('sem leitura: "Registrar à mão" só para quem enviou', () => {
    const semLeitura = registro({ documentId: 'sl', situacao: 'sem_leitura' })
    expect(acaoDoRegistroAberto(semLeitura, doc({ status: 'sem_leitura_automatica' }))).toBe('Registrar à mão')
    expect(acaoDoRegistroAberto(registro({ ...semLeitura, enviadoPor: taissa }), doc({ status: 'sem_leitura_automatica' }))).toBeNull()
  })

  it('o laudo de outra pessoa, que ninguém conferiu: "Abrir para conferir" por tentativa, no back de hoje', () => {
    const semDono = registro({
      documentId: 'sem-dono',
      situacao: 'aguardando',
      enviadoPor: { id: null, nome: null, ehVoce: false, verificado: false, grupo: null },
      origem: null,
      podeConferir: true,
    })
    expect(acaoDoRegistroAberto(semDono, doc({ status: 'aguardando_conferencia', podeConferir: true }))).toBe('Abrir para conferir')
  })

  it('o próprio laudo por tentativa, com o documento dizendo que a leitura terminou: "Conferir o laudo"', () => {
    const doBackDaDev = registro({ ...deHoje, esperaPorVoce: false, valoresAConferir: null })
    expect(acaoDoRegistroAberto(doBackDaDev, doc({ status: 'aguardando_conferencia', podeConferir: true }))).toBe('Conferir o laudo')
  })
})

describe('o cartão "Sobre a criança"', () => {
  it('na volta de quem guardou, a linha do tempo lê a hora; qualquer outro estado não vale', () => {
    expect(lerCartaoGuardado({ cartaoGuardado: '2026-11-27T17:20:00Z' })).toBe('2026-11-27T17:20:00Z')
    expect(lerCartaoGuardado(null)).toBeNull()
    expect(lerCartaoGuardado({ cartaoGuardado: 'ontem' })).toBeNull()
    expect(lerCartaoGuardado({ outra: 'coisa' })).toBeNull()
  })

  it('a hora como se fala, a mesma da escola', () => {
    const d = new Date(2026, 10, 27, 7, 5)
    expect(horaDe(d.toISOString())).toBe('7h05')
    expect(horaDe(new Date(2026, 10, 27, 14, 20).toISOString())).toBe('14h20')
  })

  it('ao abrir, o cursor fica onde se escreve: no fim do primeiro título ainda sem texto, ou no fim', () => {
    const modelo = ['Comunicação: ', 'O que acalma: ', 'Numa crise: '].join('\n')
    expect(cursorAoAbrir(modelo)).toBe('Comunicação: '.length)
    const meio = ['Comunicação: frases curtas.', 'O que acalma: ', 'Numa crise: '].join('\n')
    expect(cursorAoAbrir(meio)).toBe('Comunicação: frases curtas.\nO que acalma: '.length)
    expect(cursorAoAbrir('Comunicação: frases curtas.')).toBe('Comunicação: frases curtas.'.length)
  })
})
