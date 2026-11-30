// A linha do tempo: a casa da criança (maquetes/30-linha-do-tempo.html). Os registros como folhas penduradas no fio,
// pela data do documento; o que espera quem olha em destaque (o único ponto aceso, o único botão principal); à
// direita, o cartão "Sobre a criança", os nomes dos exames e, para a família, as observações da escola.
// Leituras: a linha do tempo (50 por vez), o cartão, os exames e, conforme quem olha, as observações ou os avisos.
// A miniatura de cada laudo vem no próprio registro: nenhuma chamada por item. Nenhum valor de exame aparece aqui.
import { useEffect, useId, useMemo, useRef, type MouseEvent, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { useLinhaDoTempo } from '../../api/consultas.ts'
import type { CriancaDaLista, Grupo } from '../../api/modelos.ts'
import { hojeIso, primeiroNomeDe } from '../../dominio/formatar.ts'
import { useArranjo } from '../../estilo/arranjo.ts'
import comum from '../../estilo/comum.module.css'
import { BotaoDeBaixar } from '../../moldura/Baixar.tsx'
import { FolhaDaFalha } from '../../moldura/FalhaNaBusca.tsx'
import { useCriancaDaRota, type PerfilNaCrianca } from '../../moldura/Sessao.tsx'
import { useAjustarTopo, useFiltroDaConstelacao, useFioDaCasa } from '../../moldura/topoDaCasa.ts'
import { textoDoErro } from '../../textos/erros.ts'
import { Aviso, BarraDeAnos, Botao, Fio, FioItem, Folha, LinkBotao } from '../../ui/index.ts'
import { AvisosParaVoce, CartaoDaCrianca, ListaDeExames, ObservacoesDaEscola } from './Coluna.tsx'
import { ItemDaLinha, idDoRegistro } from './ItemDaLinha.tsx'
import css from './linhaDoTempo.module.css'
import {
  agruparPorAno,
  constelacaoFiltra,
  filtrar,
  fraseDaEspera,
  historicoLongo,
  lerCartaoGuardado,
  olharDe,
  registroDaVez,
  textoDoCabecalho,
  type FraseDaEspera,
} from './regras.ts'
import { useAnoNaTela, useColunaPresa, useFocoNoEndereco, useTopoEncolhido } from './rolagem.ts'

const DICA_DO_FILTRO: Record<Grupo, string> = {
  familia: 'Só a família. Clique de novo para ver tudo.',
  saude: 'Só a saúde. Clique de novo para ver tudo.',
  escola: 'Só a escola. Clique de novo para ver tudo.',
}

const NENHUM_DO_GRUPO: Record<Grupo, string> = {
  familia: 'Nenhum registro enviado pela família.',
  saude: 'Nenhum registro enviado pela saúde.',
  escola: 'Nenhum registro enviado pela escola.',
}

export default function LinhaDoTempo() {
  const { crianca, perfil } = useCriancaDaRota()
  // A Guarda já levou quem não tem esta criança para outra tela.
  if (!crianca) return null
  return <CasaDaCrianca key={crianca.id} crianca={crianca} perfil={perfil} />
}

/** "a, b e c" com cada parte já pronta (os links da linha do que espera). */
function juntar(partes: ReactNode[]): ReactNode[] {
  return partes.flatMap((parte, i) => {
    if (i === 0) return [parte]
    return [i === partes.length - 1 ? ' e ' : ', ', parte]
  })
}

function LinhaDaEspera({ espera, telefone, recuo }: { espera: FraseDaEspera; telefone: boolean; recuo: number }) {
  const [unico] = espera.links
  // No telefone, com um só, a frase fica curta e o link é "Ir até ele", com 44 px de altura.
  const curta = telefone && espera.links.length === 1 && unico
  return (
    <FioItem estado="semPonto" id="espera" tabIndex={-1} className={css.espera} style={telefone ? undefined : { paddingLeft: recuo }}>
      {curta ? (
        <p className={css.esperaUm}>
          <strong>{espera.titulo}.</strong>
          <Link to={`#${idDoRegistro(unico.documentId)}`} className={comum.link}>
            Ir até ele
          </Link>
        </p>
      ) : (
        <p>
          <strong>{espera.titulo}:</strong>{' '}
          {juntar(
            espera.links.map((l) => (
              <Link key={l.documentId} to={`#${idDoRegistro(l.documentId)}`} className={comum.link}>
                {l.texto}
              </Link>
            )),
          )}
          .
        </p>
      )}
    </FioItem>
  )
}

function CasaDaCrianca({ crianca, perfil }: { crianca: CriancaDaLista; perfil: PerfilNaCrianca | null }) {
  const childId = crianca.id
  const pode = crianca.pode
  const telefone = useArranjo() === 'telefone'
  const olhar = useMemo(() => olharDe(perfil, hojeIso()), [perfil])
  const { x, recuo } = useFioDaCasa()
  const linha = useLinhaDoTempo(childId)
  const [filtroEscolhido, setFiltro] = useFiltroDaConstelacao()
  const navegar = useNavigate()
  // A volta de "Escrever o cartão" traz a hora em que guardou: o cartão diz, no lugar dele.
  const cartaoGuardado = lerCartaoGuardado(useLocation().state)
  const primeiroNome = primeiroNomeDe(crianca.nome)
  const idDoTitulo = useId()

  const dados = linha.data
  const carregou = dados !== undefined
  const registros = useMemo(() => dados?.registros ?? [], [dados])
  const temMais = dados?.temMais ?? false
  const ordenada = dados?.ordenadaPeloDocumento ?? true
  const daVez = registroDaVez(registros)
  const espera = dados ? fraseDaEspera(dados.registros, olhar) : null
  const filtra = carregou && constelacaoFiltra(registros, olhar)
  const filtro = filtra ? filtroEscolhido : null
  const visiveis = filtrar(registros, filtro)
  const longo = !telefone && historicoLongo(registros.length, temMais)
  const grupos = agruparPorAno(visiveis)
  const anos = [...new Set(grupos.map((g) => g.ano))]

  const [marca, encolhido] = useTopoEncolhido()
  const anoNaTela = useAnoNaTela(longo && encolhido, anos[0])
  const coluna = useRef<HTMLDivElement | null>(null)
  const altoDaColuna = useColunaPresa(coluna, carregou && !telefone)
  useFocoNoEndereco(carregou)

  useAjustarTopo({
    constelacaoFiltra: filtra,
    dica: filtra ? (filtro ? DICA_DO_FILTRO[filtro] : 'Clique num grupo para ver só o que ele enviou.') : undefined,
    // Um botão principal por tela: "Enviar documento" é o principal só quando a lista tem registros e nada espera
    // quem olha; na lista vazia some do topo, porque a tela já tem "Enviar o primeiro documento".
    enviar: carregou && registros.length === 0 ? 'oculto' : carregou && daVez === null ? 'principal' : 'contorno',
    aviso: espera
      ? {
          texto: espera.titulo,
          textoCurto: espera.curto,
          para: espera.links.length === 1 && espera.links[0] ? `#${idDoRegistro(espera.links[0].documentId)}` : '#espera',
        }
      : undefined,
  })

  // "Ver registros mais antigos": quando a página seguinte chega, o foco vai ao primeiro registro novo.
  const antesDeMais = useRef<number | null>(null)
  useEffect(() => {
    const antes = antesDeMais.current
    if (antes === null || registros.length <= antes) return
    antesDeMais.current = null
    const primeiroNovo = registros[antes]
    if (primeiroNovo) document.getElementById(idDoRegistro(primeiroNovo.documentId))?.focus()
  }, [registros])
  const pedirMais = () => {
    antesDeMais.current = registros.length
    linha.carregarMais()
  }

  // A barra de anos usa links de âncora: o roteador leva até o ano, e o foco vai junto.
  const irParaOAno = (evento: MouseEvent<HTMLDivElement>) => {
    const link = (evento.target as Element).closest('a')
    if (!link?.hash) return
    evento.preventDefault()
    void navegar({ hash: link.hash })
  }

  const familiaBaixa = olhar.familia && pode.baixarLinhaDoTempo && carregou && registros.length > 0
  const textoDoCab = carregou
    ? textoDoCabecalho({ total: registros.length, filtrados: visiveis.length, grupo: filtro, temMais, ordenada, olhar })
    : null

  // Os itens do fio, em ordem: a linha do que espera, os registros (com os anos no histórico longo), o fim.
  const itens: ReactNode[] = []
  const continua = !telefone && filtro === null && !olhar.essencial && !temMais && visiveis.length > 0
  if (!carregou) {
    if (linha.isError) {
      // 404: a criança saiu da conta (acesso revogado) ou não existe; a tela não diz qual dos dois.
      itens.push(
        <FioItem key="falha" estado="futuro" fim py={telefone ? 30 : 38} className={css.item} style={telefone ? undefined : { paddingLeft: recuo }}>
          <FolhaDaFalha
            titulo="Não deu para buscar a linha do tempo"
            nivel="h3"
            erro={linha.error}
            contexto={`O histórico de ${primeiroNome} continua guardado.`}
            aoTentarDeNovo={() => void linha.refetch()}
            naoEncontradoLevaAsCriancas
          />
        </FioItem>,
      )
    } else {
      itens.push(
        <FioItem key="buscando" estado="aceso" fim py={12} className={css.item} style={telefone ? undefined : { paddingLeft: recuo }}>
          <p className={css.buscando} role="status">
            Buscando os registros de {primeiroNome}
          </p>
        </FioItem>,
      )
    }
  } else if (registros.length === 0) {
    itens.push(
      <FioItem
        key="comeco"
        estado={pode.enviarDocumento ? 'aceso' : 'futuro'}
        fim
        py={telefone ? 30 : 41}
        className={css.item}
        style={telefone ? undefined : { paddingLeft: recuo }}
      >
        <Folha como="section" nova className={css.comeco} aria-labelledby={`${idDoTitulo}-comeco`}>
          <h3 id={`${idDoTitulo}-comeco`}>
            {olhar.essencial ? `Os documentos que você enviar sobre ${primeiroNome} ficam aqui` : `A linha do tempo de ${primeiroNome} começa aqui`}
          </h3>
          <p>
            {olhar.essencial
              ? 'Cada documento entra neste fio pela data do documento, com o seu nome.'
              : telefone
                ? 'Cada documento enviado entra neste fio pela data do documento. Num laudo de exames, o sistema lê os valores; se ficar alguma dúvida, você confere antes de entrar.'
                : 'Cada documento enviado entra neste fio pela data do documento, com o nome de quem enviou. Num laudo de exames, o sistema lê os valores; se ficar alguma dúvida, você confere antes de entrar. Outro documento entra com a data e o tipo que você informar.'}
          </p>
          {pode.enviarDocumento ? (
            <LinkBotao to={`/c/${childId}/enviar`} cheio={telefone} alto={telefone}>
              Enviar o primeiro documento
            </LinkBotao>
          ) : null}
        </Folha>
      </FioItem>,
    )
  } else {
    if (espera && filtro === null) itens.push(<LinhaDaEspera key="espera" espera={espera} telefone={telefone} recuo={recuo} />)
    const ultimo = visiveis[visiveis.length - 1]
    const item = (r: (typeof visiveis)[number], comAno: boolean) => (
      <ItemDaLinha
        key={r.documentId}
        registro={r}
        olhar={olhar}
        childId={childId}
        daVez={r === daVez}
        telefone={telefone}
        comAno={comAno}
        ordenada={ordenada}
        fim={r === ultimo && !continua && !temMais}
        recuo={recuo}
        podeEnviar={pode.enviarDocumento}
      />
    )
    if (longo) {
      const vistos = new Set<string>()
      grupos.forEach((grupo, i) => {
        const primeiraVez = !vistos.has(grupo.ano)
        vistos.add(grupo.ano)
        itens.push(
          <FioItem
            key={`ano-${grupo.ano}-${i}`}
            estado="semPonto"
            id={primeiraVez ? `ano-${grupo.ano}` : undefined}
            data-ano={grupo.ano}
            tabIndex={-1}
            className={css.anoItem}
          >
            <p className={css.ano}>{grupo.ano}</p>
          </FioItem>,
        )
        for (const r of grupo.registros) itens.push(item(r, false))
      })
    } else {
      for (const r of visiveis) itens.push(item(r, true))
    }
    if (visiveis.length === 0 && filtro !== null) {
      itens.push(
        <FioItem key="nenhum" estado="futuro" fim py={11} className={css.item} style={telefone ? undefined : { paddingLeft: recuo }}>
          <p className={css.nenhum}>{NENHUM_DO_GRUPO[filtro]}</p>
        </FioItem>,
      )
    }
    if (temMais) {
      itens.push(
        <FioItem key="mais" fim py={22} className={`${css.item} ${css.mais}`} style={telefone ? undefined : { paddingLeft: recuo }}>
          <Botao variante="contorno" carregando={linha.carregandoMais} textoCarregando="Buscando os mais antigos" onClick={pedirMais}>
            Ver registros mais antigos
          </Botao>
          <p className={css.meta}>Até aqui, os {registros.length} documentos mais recentes.</p>
          {linha.isFetchNextPageError ? (
            <Aviso tom="falha" titulo={textoDoErro(linha.error).titulo}>
              {textoDoErro(linha.error).oQueFazer}
            </Aviso>
          ) : null}
        </FioItem>,
      )
    }
  }

  const cabFiltrada = filtro !== null
  const colunaDaDireita = (
    <>
      {olhar.familia && pode.verEscola ? <ObservacoesDaEscola childId={childId} /> : null}
      <CartaoDaCrianca
        childId={childId}
        primeiroNome={primeiroNome}
        podeEditar={pode.editarSobre}
        // Só com a coluna à vista: o foco vai para a frase, e coluna escondida não recebe foco.
        guardadoEm={carregou ? cartaoGuardado : null}
      />
      {pode.verExames ? <ListaDeExames childId={childId} /> : null}
      {telefone && familiaBaixa ? (
        <BotaoDeBaixar
          oQue={{ tipo: 'linha_do_tempo', childId }}
          rotulo="Baixar a linha do tempo em PDF"
          titulo="Baixar a linha do tempo em PDF"
          variante="neutro"
          cheio
          className={css.baixar}
        />
      ) : null}
    </>
  )
  const avisos = carregou && olhar.essencial && pode.lerAvisos ? <AvisosParaVoce childId={childId} /> : null

  return (
    <div className={css.tela}>
      <div ref={marca} className={css.sentinela} aria-hidden="true" />
      {longo && encolhido ? (
        <div className={css.barraPresa} onClickCapture={irParaOAno}>
          <BarraDeAnos anos={anos.map((ano) => ({ ano, href: `#ano-${ano}` }))} atual={anoNaTela} recuo={recuo} presaEm={108} />
        </div>
      ) : null}
      <div className={[css.corpo, cabFiltrada ? css.filtrada : null].filter(Boolean).join(' ')}>
        <section className={css.lista} aria-labelledby={idDoTitulo}>
          <div className={[css.cab, cabFiltrada ? css.cabFiltrada : null].filter(Boolean).join(' ')}>
            <h2 id={idDoTitulo} className={telefone && !cabFiltrada ? comum.soLeitor : undefined}>
              Linha do tempo
            </h2>
            {textoDoCab ? (
              <p aria-live="polite" className={telefone && !cabFiltrada ? comum.soLeitor : undefined}>
                {textoDoCab}
              </p>
            ) : null}
            {cabFiltrada || (familiaBaixa && !telefone) ? (
              <div className={css.aDireita}>
                {cabFiltrada ? (
                  <Botao variante="neutro" onClick={() => setFiltro(null)}>
                    Ver todos os registros
                  </Botao>
                ) : null}
                {familiaBaixa && !telefone ? (
                  <BotaoDeBaixar
                    oQue={{ tipo: 'linha_do_tempo', childId }}
                    rotulo="Baixar a linha do tempo em PDF"
                    titulo="Baixar a linha do tempo em PDF"
                    variante="neutro"
                  />
                ) : null}
              </div>
            ) : null}
          </div>
          <Fio x={x} entre={telefone ? 16 : 12} py={telefone ? 12 : undefined} continua={continua} className={css.fio}>
            {itens}
          </Fio>
          {carregou && olhar.essencial && registros.length > 0 ? (
            <p className={css.notaFio}>Os documentos que você enviar sobre {primeiroNome} ficam neste fio, com o seu nome.</p>
          ) : null}
          {telefone ? null : avisos}
        </section>
        <div ref={coluna} className={css.direita} hidden={!carregou} style={altoDaColuna === undefined ? undefined : { top: altoDaColuna }}>
          {colunaDaDireita}
        </div>
        {telefone ? avisos : null}
      </div>
    </div>
  )
}
