// A vitrine das peças, só no desenvolvimento (/pecas). Mostra as peças de verdade em todos os estados, para
// comparar com web/maquetes/00-sistema.html. /pecas?quadro=casa e ?quadro=tarefa montam as telas de referência
// de maquetes/07-o-fio.html só com as peças; ?quadro=ceu, a lista de crianças de 60-entrar.html. Só dado fictício.
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import laudo from '../../../duplo/acervo/laudo01-p1.png'
import laudo2 from '../../../duplo/acervo/laudo01-p2.png'
import comum from '../../estilo/comum.module.css'
import { useArranjo } from '../../estilo/arranjo.ts'
import type { EstadoDaEstrela, Grupo } from '../../api/modelos.ts'
import {
  Aviso,
  BarraDeAnos,
  Botao,
  Campo,
  CampoDeCodigo,
  CampoDeTexto,
  CenaDoFio,
  Ceu,
  CeuInteiro,
  Constelacao,
  Conta,
  CriancaNoFio,
  Dialogo,
  Doca,
  Ficticio,
  Fio,
  FioData,
  FioItem,
  FioNoCeu,
  FioPasso,
  Folha,
  ItemDeConferencia,
  larguraDaPipa,
  LinkBotao,
  Miniatura,
  Nav,
  PalavraDaMarca,
  Pipa,
  Selo,
  Selos,
  Topo,
  Visor,
  Voltar,
} from '../index.ts'
import css from './vitrine.module.css'

const NOME = 'Benício Pedrassi Ervedal'
const ESTRELAS: Record<Grupo, EstadoDaEstrela> = { familia: 'presente', saude: 'acesa', escola: 'presente' }
const QUEM = { familia: 'A mãe, responsável', saude: 'Você e Taíssa', escola: 'Escola Girassol' }

export default function Vitrine() {
  const [pedido] = useSearchParams()
  const quadro = pedido.get('quadro')
  useEffect(() => {
    document.title = 'Peças do fio'
  }, [])
  if (quadro === 'casa') return <QuadroCasa />
  if (quadro === 'tarefa') return <QuadroTarefa />
  if (quadro === 'ceu') return <QuadroCeu />
  return <Folheto />
}

function Folheto() {
  return (
    <>
      <Ceu como="header" anda className={css.cabeca}>
        <div className={css.dentro}>
          <Pipa altura={88} />
          <h1>As peças do fio</h1>
          <p>
            As peças de src/ui, de verdade, em todos os estados. Compare com maquetes/00-sistema.html. Passe o mouse,
            use Tab para ver o foco e segure o clique para ver o apertado (o mesmo do dedo no telefone).
          </p>
          <div className={css.quadros}>
            <Ficticio />
            <LinkBotao to="/pecas?quadro=casa" variante="contorno">
              Linha do tempo montada
            </LinkBotao>
            <LinkBotao to="/pecas?quadro=tarefa" variante="contorno">
              Conferir montado
            </LinkBotao>
            <LinkBotao to="/pecas?quadro=ceu" variante="contorno">
              Crianças no céu
            </LinkBotao>
          </div>
        </div>
      </Ceu>
      <SecaoCores />
      <SecaoBotoes />
      <SecaoCampos />
      <SecaoSelos />
      <SecaoFolhas />
      <SecaoInteracao />
      <SecaoFio />
      <SecaoCeu />
      <SecaoTopos />
      <SecaoConferencia />
      <SecaoVisor />
      <SecaoLetras />
    </>
  )
}

function Secao({ titulo, texto, children }: { titulo: string; texto?: string; children: ReactNode }) {
  return (
    <section className={css.secao}>
      <div className={css.dentro}>
        <h2>{titulo}</h2>
        {texto ? <p>{texto}</p> : null}
        {children}
      </div>
    </section>
  )
}

function SecaoCores() {
  const cores = [
    ['Petróleo escuro', '#0E2F33', 'Topo, tinta'],
    ['Petróleo', '#17877A', 'Só destaque grande'],
    ['Petróleo forte', '#147A6E', 'Botão, fio, link'],
    ['Petróleo claro', '#E3F2EF', 'Selo conferido'],
    ['Névoa (campo)', '#E5EBEB', 'Campo de trabalho'],
    ['Branco', '#FFFFFF', 'Folha, papel, controle'],
  ]
  return (
    <Secao titulo="Cores" texto="As cinco da marca e o campo. Vêm de estilo/gerado/tokens.css, copiado das maquetes.">
      <div className={`${css.grade} ${css.cores}`}>
        {cores.map(([nome, valor, uso]) => (
          <div key={nome} className={css.cor}>
            <i style={{ background: valor }} />
            <div>
              <b>{nome}</b>
              {valor}
              <br />
              {uso}
            </div>
          </div>
        ))}
      </div>
    </Secao>
  )
}

function SecaoBotoes() {
  const [carregando, setCarregando] = useState(false)
  const linhas = (
    <>
      <div className={css.linha}>
        <Botao>Guardar</Botao>
        <Botao variante="contorno">Guardar sem gráfico</Botao>
        <Botao variante="neutro">Não é exame</Botao>
      </div>
      <div className={css.linha}>
        <Botao disabled>Confirmar laudo</Botao>
        <Botao variante="neutro" compacto>
          Ver
        </Botao>
      </div>
      <div className={css.linha}>
        <Botao carregando textoCarregando="Guardando">
          Guardar
        </Botao>
        <Botao variante="contorno" carregando textoCarregando="Baixando">
          Baixar
        </Botao>
        <Botao variante="neutro" carregando textoCarregando="Abrindo">
          Abrir
        </Botao>
      </div>
    </>
  )
  return (
    <Secao
      titulo="Botões"
      texto="Um principal por tela. Desligado (com a frase do que falta, na tela), andando (a cor da variante, o gerúndio no rótulo e o fio sendo fiado embaixo dele: não parece desligado) e compacto (36 px; 44 no telefone). No mouse o fundo desce um passo; no dedo, o botão desce 1 px."
    >
      <div className={`${css.grade} ${css.tres}`}>
        <Folha className={css.bloco}>
          <h3>Sobre folha</h3>
          {linhas}
        </Folha>
        <div className={css.sobreCampo}>
          <h3 className={css.r} style={{ fontSize: 22 }}>
            Sobre o campo
          </h3>
          {linhas}
        </div>
        <Ceu className={css.sobreEscuro}>
          <h3 className={css.r} style={{ fontSize: 22 }}>
            Sobre o escuro
          </h3>
          <div className={css.linha}>
            <Botao>Enviar documento</Botao>
            <Botao variante="contorno">Voltar</Botao>
          </div>
          <div className={css.linha}>
            <Nav childId="exemplo" comExames atual="linha" />
          </div>
          <div className={css.linha}>
            <Botao variante="neutro">Ver</Botao>
            <Botao disabled>Confirmar</Botao>
            <Botao carregando textoCarregando="Enviando">
              Enviar
            </Botao>
          </div>
        </Ceu>
      </div>
      <div className={css.linha}>
        <Botao alto onClick={() => setCarregando((c) => !c)} carregando={carregando} textoCarregando="Enviando">
          48 px de altura (toque para andar)
        </Botao>
        <LinkBotao to="/pecas" variante="contorno">
          Link com cara de botão
        </LinkBotao>
        <Voltar para="/pecas" />
      </div>
      <div className={css.linha} style={{ maxWidth: 360 }}>
        <Botao cheio>Cheio: a largura toda</Botao>
      </div>
    </Secao>
  )
}

function SecaoCampos() {
  const [valor, setValor] = useState('5,1')
  const [vazio, setVazio] = useState('')
  const [data, setData] = useState('1903')
  const [codigo, setCodigo] = useState('48293')
  const [texto, setTexto] = useState('Chegou cansado. Fez duas pausas no canto calmo e participou da aula de artes.')
  const [longo, setLongo] = useState('Hoje o Benício chegou cansado e ficou quieto na entrada. '.repeat(19))
  const emUso = useRef<HTMLInputElement | null>(null)
  useEffect(() => {
    emUso.current?.focus({ preventScroll: true })
  }, [])
  return (
    <Secao titulo="Campos" texto="Rótulo sempre em cima, unidade dentro da caixa, erro em texto (a paleta não tem cor de erro), a data põe as barras sozinha.">
      <div className={`${css.grade} ${css.duas}`}>
        <Folha className={css.bloco}>
          <h3>Campo</h3>
          <div className={css.campos}>
            <Campo rotulo="Valor que está no laudo" valor={vazio} aoMudar={setVazio} unidade="%" mascara="numero" placeholder="0,0" largura={200} />
            <Campo
              ref={emUso}
              rotulo="Em uso, com os botões ao lado"
              valor={valor}
              aoMudar={setValor}
              unidade="%"
              mascara="numero"
              largura={200}
              aoLado={
                <>
                  <Botao>Guardar</Botao>
                  <Botao variante="neutro">Não é exame</Botao>
                </>
              }
            />
            <Campo
              rotulo="Valor que está no laudo, em x10³/µL"
              valor="323"
              aoMudar={() => undefined}
              unidade="x10³/µL"
              largura={200}
              nota={
                <>
                  Será guardado como <strong>323.000 /mm³</strong>, a unidade das plaquetas em Exames.
                </>
              }
            />
            <Campo
              rotulo="Com erro"
              valor="51"
              aoMudar={() => undefined}
              unidade="%"
              largura={200}
              erro={
                <>
                  <strong>Não deu para saber se foi guardado.</strong> A conexão caiu no caminho. Tente de novo.
                </>
              }
            />
            <Campo rotulo="Desligado" valor="5,1" aoMudar={() => undefined} unidade="%" largura={200} disabled />
          </div>
        </Folha>
        <Folha className={css.bloco}>
          <h3>Data, código e texto</h3>
          <div className={css.campos}>
            <Campo rotulo="Data da coleta" valor={data} aoMudar={setData} mascara="data" largura={200} ajuda="A data vai até hoje. As barras entram sozinhas." />
            <CampoDeCodigo rotulo="Código do SMS" valor={codigo} aoMudar={setCodigo} />
            <CampoDeCodigo rotulo="Código, grande (entrar)" grande valor="482931" aoMudar={() => undefined} aoLado={<Botao alto>Entrar</Botao>} />
            <CampoDeTexto rotulo="O que aconteceu" valor={texto} aoMudar={setTexto} limite={1000} />
            <CampoDeTexto rotulo="Passou do limite" valor={longo} aoMudar={setLongo} limite={1000} />
          </div>
        </Folha>
      </div>
    </Secao>
  )
}

function SecaoSelos() {
  return (
    <Secao titulo="Selos" texto="O selo leva o ponto do fio: vazado em quem espera, cheio em quem foi conferido.">
      <Folha className={css.bloco} style={{ marginTop: 28 }}>
        <Selos>
          <Selo codigo="aguardando_confirmacao" />
          <Selo codigo="conferido" />
          <Selo tipo="lendo">Lendo</Selo>
          <Selo codigo="enviado_pela_familia" />
          <Selo tipo="familia">Informado pela família em 20/11/2026</Selo>
          <Selo codigo="registrado_a_mao" />
          <Selo codigo="nao_confirmado" />
          <Selo codigo="recusado" />
        </Selos>
        <div className={`${css.linha} ${css.lupa}`}>
          <Selo codigo="aguardando_confirmacao" />
          <Selo codigo="conferido" />
        </div>
      </Folha>
    </Secao>
  )
}

function SecaoFolhas() {
  const [aberto, setAberto] = useState(false)
  return (
    <Secao titulo="Folha, papel, avisos e diálogo" texto="A folha é o registro pousado no campo. O aviso fala do que falhou ou pergunta antes de guardar.">
      <div className={`${css.grade} ${css.tres}`}>
        <Folha className={css.bloco}>
          <h3>Folha</h3>
          <p>Branca, linha de 1 px, canto de 4 px.</p>
        </Folha>
        <Folha nova className={css.bloco}>
          <h3>Folha nova</h3>
          <p>O registro que pede atenção.</p>
        </Folha>
        <Folha className={css.bloco}>
          <h3>Miniatura</h3>
          <div className={css.linha}>
            <Miniatura src={laudo} alt="Primeira página do laudo de exemplo" />
            <Miniatura src={laudo} grande alt="Primeira página do laudo de exemplo, maior" />
            <Miniatura src={null} alt="Página ainda chegando" />
          </div>
        </Folha>
      </div>
      <div className={`${css.grade} ${css.tres}`}>
        <Aviso titulo="Não deu para saber se foi guardado.">A conexão caiu no caminho. O 5,1 continua no campo: tente de novo.</Aviso>
        <Aviso
          tom="pergunta"
          titulo="É 51 mesmo?"
          acoes={
            <>
              <Botao>Sim, guardar 51 %</Botao>
              <Botao variante="neutro">Escrever de novo</Botao>
            </>
          }
        >
          Foi este o número que o leitor deixou em dúvida.
        </Aviso>
        <Aviso tom="nota" titulo="Muitos pedidos desta rede em pouco tempo.">
          Espere 1 minuto e peça de novo.
        </Aviso>
      </div>
      <div className={css.linha}>
        <Botao variante="contorno" onClick={() => setAberto(true)}>
          Abrir o diálogo
        </Botao>
        <span className={css.nota}>Esc fecha; o foco fica preso dentro e volta para o botão.</span>
      </div>
      <Dialogo
        aberto={aberto}
        aoFechar={() => setAberto(false)}
        titulo="Baixar o laudo de 12/08/2024"
        acoes={
          <>
            <Botao onClick={() => setAberto(false)}>Confirmar e baixar</Botao>
            <Botao variante="neutro" onClick={() => setAberto(false)}>
              Cancelar
            </Botao>
          </>
        }
      >
        <p>Mandamos agora um código de 6 números por SMS para o celular da sua conta. Ele vale por 10 minutos.</p>
        <CampoDeCodigo rotulo="Código do SMS" valor="" aoMudar={() => undefined} />
      </Dialogo>
    </Secao>
  )
}

/** A linguagem de interação (src/ui/LEIA.md): a folha e a linha que abrem, o link de texto e o que entra no lugar. */
function SecaoInteracao() {
  const [aberto, setAberto] = useState(false)
  return (
    <Secao
      titulo="Interação"
      texto="A coisa responde no próprio lugar, no tom da peça, em 150 ms; nada novo aparece que não seja texto. Passe o mouse, use Tab e segure o clique: a folha que abre escurece a borda, sublinha o título e acende o ponto do fio; a miniatura responde junto; a linha que abre ganha a folha."
    >
      <div className={`${css.grade} ${css.duas}`}>
        <div className={css.sobreCampo}>
          <h3 className={css.r} style={{ fontSize: 22 }}>
            Folha que abre
          </h3>
          <Fio x={12} entre={14} style={{ marginTop: 16 }}>
            <FioItem className={css.itemQueAbre}>
              <Link to="/pecas" data-abre="" tabIndex={-1} aria-hidden="true" className={css.penduradaDemo}>
                <Miniatura src={laudo} alt="" />
              </Link>
              <Folha como="article" abre className={css.registro}>
                <div>
                  <h4>
                    <Link to="/pecas" data-abre="">
                      Laudo de exames, Laboratório Quelvara
                    </Link>
                  </h4>
                  <p className={css.meta}>Enviado em 26/11/2026 por você.</p>
                </div>
                <Selo codigo="conferido" />
              </Folha>
            </FioItem>
            <FioItem className={css.itemQueAbre} fim>
              <Folha como="article" abre className={css.registro}>
                <div>
                  <h4>
                    <Link to="/pecas" data-abre="">
                      Relatório de fonoaudiologia
                    </Link>
                  </h4>
                  <p className={css.meta}>Data informada por Taíssa Moreira Valente</p>
                </div>
                <Selo codigo="registrado_a_mao" />
              </Folha>
            </FioItem>
          </Fio>
        </div>
        <div className={css.sobreCampo}>
          <h3 className={css.r} style={{ fontSize: 22 }}>
            Linha que abre, link e o que entra
          </h3>
          <Fio x={12} entre={0} py={24} style={{ marginTop: 16 }}>
            {['Hemoglobina glicada (HbA1c)', 'Colesterol total', 'GAMA GT'].map((nome, i) => (
              <FioItem key={nome} className={css.itemDaLinha} fim={i === 2}>
                <div className={`${comum.linhaQueAbre} ${css.linhaDemo}`}>
                  <Link to="/pecas" data-abre="">
                    {nome}
                  </Link>
                  <span className={css.nota}>3 valores</span>
                </div>
              </FioItem>
            ))}
          </Fio>
          <div className={css.linha}>
            <Link className={comum.link} to="/pecas">
              Ver os 6 exames
            </Link>
            <Botao variante="neutro" compacto aria-expanded={aberto} onClick={() => setAberto((a) => !a)}>
              {aberto ? 'Recolher' : 'Ver'}
            </Botao>
          </div>
          {aberto ? (
            <p className={`${comum.entra} ${css.nota}`} style={{ marginTop: 12 }}>
              O que entra no lugar aparece com a opacidade e sobe 4 px, em 150 ms. Nunca anima altura.
            </p>
          ) : null}
        </div>
      </div>
      <Ceu className={css.criancasDemo} style={{ marginTop: 24 }}>
        <FioNoCeu x={16} entre={0} py={27}>
          <CriancaNoFio nome={NOME} para="/pecas" pendencia="1 laudo espera você conferir" papel="Saúde, nível tudo" style={{ paddingLeft: 48 }} />
          <CriancaNoFio nome="Leocádia Morvante Isquel" para="/pecas" papel="Saúde, nível essencial" fim style={{ paddingLeft: 48 }} />
        </FioNoCeu>
      </Ceu>
    </Secao>
  )
}

function SecaoFio() {
  return (
    <Secao
      titulo="O fio"
      texto="Sai da ponta da pipa e liga o que a tela tem. Para antes de tocar em cada ponto. Aceso: o que pede atenção (pulsa três vezes). Vazado: o que ainda vai acontecer. Fiando: a página em leitura."
    >
      <div className={`${css.grade} ${css.duas}`}>
        <Folha className={`${css.bloco} ${css.fioDemo}`} style={{ '--fundo-do-fio': 'var(--branco)' } as CSSProperties}>
          <h3>As partes</h3>
          <Fio x={12} entre={0} py={24} style={{ marginTop: 12 }}>
            <FioItem estado="aceso" className={css.itemDemo}>
              <b>Ponto aceso</b>
              <span className={css.nota}>O registro que espera por quem está na tela.</span>
            </FioItem>
            <FioItem className={css.itemDemo}>
              <b>Ponto</b>
              <span className={css.nota}>Cada registro, cada item, cada passo.</span>
            </FioItem>
            <FioItem estado="semPonto" className={css.itemDemo}>
              <b>Sem ponto</b>
              <span className={css.nota}>O fio passa direto.</span>
            </FioItem>
            <FioItem estado="fiando" antes={48} className={css.itemDemo}>
              <b>Fiando</b>
              <span className={css.nota}>Lendo a página 2 de 2. O ponto acende quando termina.</span>
            </FioItem>
            <FioItem estado="futuro" fim className={css.itemDemo}>
              <b>Vazado, no fim</b>
              <span className={css.nota}>A ação que fecha a tarefa, enquanto está desligada.</span>
            </FioItem>
          </Fio>
        </Folha>
        <div className={css.sobreCampo}>
          <h3 className={css.r} style={{ fontSize: 22 }}>
            Data e passo
          </h3>
          <Fio x={140} entre={16} style={{ marginTop: 16 }}>
            <FioItem style={{ paddingLeft: 172, minHeight: 64 }}>
              <FioData principal="05 set" apoio="2025" style={{ left: 0, width: 116 }} />
              <span>Relatório de fonoaudiologia</span>
            </FioItem>
            <FioPasso titulo="Link aberto neste computador" detalhe="Você pediu o link e clicou em Entrar." style={{ paddingLeft: 172 }} />
            <FioPasso estado="futuro" fim titulo="Depois: confirmar o laudo" style={{ paddingLeft: 172 }} />
          </Fio>
        </div>
      </div>
    </Secao>
  )
}

function SecaoCeu() {
  const [escolhido, setEscolhido] = useState<Grupo | null>('saude')
  return (
    <Secao titulo="O céu e as três estrelas" texto="Estrelas pequenas e apagadas no fundo; família, saúde e escola são as únicas grandes e claras.">
      <div className={css.grade}>
        <Ceu anda className={css.ceuDemo}>
          <div>
            <Constelacao estrelas={{ familia: 'presente', saude: 'acesa', escola: 'apagada' }} quem={{ familia: 'já cuida', saude: 'Você', escola: 'ainda ninguém' }} viva />
          </div>
        </Ceu>
      </div>
      <div className={`${css.grade} ${css.duas}`}>
        <Ceu className={css.sobreEscuro} style={{ height: 200 }}>
          <Constelacao estrelas={ESTRELAS} quem={QUEM} reduzida filtro={{ escolhido, aoEscolher: setEscolhido }} />
        </Ceu>
        <Ceu className={css.sobreEscuro} style={{ height: 200, paddingTop: 48 }}>
          <Constelacao estrelas={{ familia: 'acesa', saude: 'presente', escola: 'presente' }} forma="linha" />
        </Ceu>
      </div>
      <p className={css.nota} style={{ marginTop: 14 }}>
        À esquerda, a do topo grande (0,7) como filtro: a estrela e o nome de cada grupo são o mesmo botão, e o nome acende e sublinha no mouse, no foco e no dedo. À direita, a linha do telefone. O céu só anda no topo grande e nas telas de céu inteiro.
      </p>
    </Secao>
  )
}

function SecaoTopos() {
  return (
    <Secao titulo="Topos" texto="Grande (a casa da criança), curto de seção (Exames) e curto de tarefa. Abra os quadros montados para ver o fio de entrada.">
      <div className={css.grade} style={{ gap: 32 }}>
        <CenaDoFio>
          <Topo
            tipo="grande"
            nome={NOME}
            apoio="9 anos, nasceu em 31/08/2017"
            nav={<Nav childId="exemplo" comExames atual="linha" />}
            conta={<Conta nome="Dra. Iolanda Ferraz Quintal" quantasCriancas={8} />}
            acao={
              <LinkBotao to="/pecas" variante="contorno">
                Enviar documento
              </LinkBotao>
            }
            constelacao={<ConstelacaoDoTopo />}
            encolhe={false}
          />
        </CenaDoFio>
        <CenaDoFio>
          <Topo
            tipo="secao"
            nome={NOME}
            nomeCurto="Benício"
            apoio="Exames. Só valores conferidos"
            nav={<Nav childId="exemplo" comExames atual="exames" />}
            conta={<Conta nome="Dra. Iolanda Ferraz Quintal" quantasCriancas={8} />}
          />
        </CenaDoFio>
        <CenaDoFio>
          <Topo
            tipo="tarefa"
            nome={NOME}
            nomeCurto="Benício"
            apoio="Laudo de exames, Laboratório Quelvara, coleta em 19/03/2024"
            apoio2="2 páginas, 23 valores lidos"
            voltar={{ para: '/pecas' }}
          />
        </CenaDoFio>
        <div className={css.linha}>
          <Ceu className={css.quadradoEscuro}>
            <PalavraDaMarca altura={18} style={{ position: 'absolute', left: 12, top: 12 }} />
            {/* A pipa centrada debaixo da palavra, no mesmo eixo (o logotipo vertical da marca) */}
            <Pipa altura={44} style={{ position: 'absolute', left: 12 + (18 * 884.85) / 150.32 / 2 - larguraDaPipa(44) / 2, top: 38 }} />
          </Ceu>
          <span className={css.nota}>A marca como máscara na cor do texto: a palavra e a pipa.</span>
        </div>
      </div>
      <Doca>
        <Nav childId="exemplo" comExames naDoca atual="linha" />
        <LinkBotao to="/pecas">Enviar documento</LinkBotao>
      </Doca>
    </Secao>
  )
}

function ConstelacaoDoTopo() {
  const telefone = useArranjo() === 'telefone'
  return <Constelacao estrelas={ESTRELAS} quem={telefone ? undefined : QUEM} forma={telefone ? 'linha' : 'caixa'} reduzida={!telefone} />
}

function SecaoConferencia() {
  const [valor, setValor] = useState('5,1')
  return (
    <Secao titulo="Item da conferência e barra de anos">
      <div className={`${css.grade} ${css.duas}`}>
        <ItemDeConferencia
          daVez
          titulo="Hemoglobina glicada (HbA1c)"
          contagem="1 de 2"
          lido="51 %"
          referencia="4,0 a 5,6 %"
          motivo="O leitor não tem certeza deste número. Confira no laudo."
        >
          <Campo
            rotulo="Valor que está no laudo"
            valor={valor}
            aoMudar={setValor}
            unidade="%"
            mascara="numero"
            largura={200}
            aoLado={
              <>
                <Botao>Guardar</Botao>
                <Botao variante="neutro" style={{ marginLeft: 'auto' }}>
                  Não é exame
                </Botao>
              </>
            }
          />
        </ItemDeConferencia>
        <ItemDeConferencia
          titulo="GAMA GT"
          contagem={
            <>
              2 de 2, o leitor leu <strong>12 UI/L</strong>
            </>
          }
          motivo="O leitor não reconheceu o nome deste exame. O valor fica guardado no laudo e não entra nos gráficos de exame."
        >
          <Botao variante="contorno">Guardar sem gráfico</Botao>
        </ItemDeConferencia>
      </div>
      <BarraDeAnos
        presaEm={0}
        anos={[
          { ano: '2025', href: '#ano-2025' },
          { ano: '2024', href: '#ano-2024' },
          { ano: '2023', href: '#ano-2023' },
          { ano: '2022', href: '#ano-2022' },
        ]}
        atual="2023"
      />
    </Secao>
  )
}

function SecaoVisor() {
  const [pagina, setPagina] = useState(1)
  return (
    <Secao titulo="Visor" texto="O papel em tamanho de leitura, aberto no alto à esquerda. Arraste, role, faça pinça, use as setas. Os controles ficam embaixo do papel.">
      <div style={{ maxWidth: 660, marginTop: 28 }}>
        <Visor
          className={css.visorDemo}
          chave="vitrine"
          src={pagina === 1 ? laudo : laudo2}
          alt={`Laudo de exames do Laboratório Quelvara, página ${pagina}, como foi enviado`}
          pagina={pagina}
          totalDePaginas={2}
          aoTrocarPagina={setPagina}
          dica="Arraste o papel para ver o resto."
        />
      </div>
    </Secao>
  )
}

function SecaoLetras() {
  return (
    <Secao titulo="Letras" texto="Sanduleak Redonda em título e número grande, com 20 px ou mais e um peso só. Inter no resto.">
      <Folha className={css.bloco} style={{ marginTop: 28 }}>
        <div className={css.letra}>
          <small>Redonda 40, nome no topo grande</small>
          <span className={css.r} style={{ fontSize: 40, lineHeight: '46px' }}>
            {NOME}
          </span>
        </div>
        <div className={css.letra}>
          <small>Redonda 52, número lido</small>
          <span className={css.r} style={{ fontSize: 52, lineHeight: '58px' }}>
            51 %
          </span>
        </div>
        <div className={css.letra}>
          <small>Redonda 28, título de seção</small>
          <span className={css.r} style={{ fontSize: 28, lineHeight: '34px' }}>
            Laudo de exames, Laboratório Quelvara
          </span>
        </div>
        <div className={css.letra}>
          <small>Inter 16, texto</small>
          <span>O leitor não tem certeza deste número. Confira no laudo.</span>
        </div>
        <div className={css.letra}>
          <small>Inter 600 15, botão e navegação</small>
          <span style={{ fontSize: 15, fontWeight: 600 }}>Conferir 2 valores</span>
        </div>
      </Folha>
    </Secao>
  )
}

/** A linha do tempo de maquetes/07-o-fio.html (inicio-c e inicio-t), montada só com as peças. */
function QuadroCasa() {
  const telefone = useArranjo() === 'telefone'
  return (
    <CenaDoFio atraso={0.9}>
      <Topo
        tipo="grande"
        nome={NOME}
        nomeCurto="Benício"
        apoio={telefone ? '9 anos' : '9 anos, nasceu em 31/08/2017'}
        nav={<Nav childId="exemplo" comExames atual="linha" />}
        conta={<Conta nome="Dra. Iolanda Ferraz Quintal" quantasCriancas={8} />}
        acao={
          <LinkBotao to="/pecas" variante="contorno">
            Enviar documento
          </LinkBotao>
        }
        aviso={<Link to="/pecas">1 laudo espera você conferir</Link>}
        constelacao={<ConstelacaoDoTopo />}
      />
      <div className={css.quadroCasa}>
        <section>
          <div className={css.cab}>
            <h2>Linha do tempo</h2>
            {telefone ? null : <p>5 registros, pela data do documento</p>}
          </div>
          <Fio x={telefone ? 28 : 168} entre={12} continua style={{ marginTop: 16 }}>
            <FioItem estado="semPonto" py={12} className={css.espera}>
              <p>
                <strong>1 laudo espera você conferir:</strong> <a href="#novo">o que você enviou hoje, com coleta em 19/03/2024</a>
              </p>
            </FioItem>
            <ItemDaCasa data={['05 set', '2025']} titulo="Relatório de fonoaudiologia" meta="Sem leitura automática. Data informada por Taíssa Moreira Valente, não verificado" selo={<Selo codigo="registrado_a_mao" />} />
            <ItemDaCasa data={['12 ago', '2024']} titulo="Laudo de exames, Lumeral Medicina Diagnóstica" meta="Enviado em 26/11/2026 por você. Lido sem nenhuma dúvida." selo={<Selo codigo="conferido" />} mini />
            <FioItem estado="aceso" py={37} className={css.itemCasa} id="novo">
              {telefone ? null : <FioData principal="19 mar" apoio="2024" className={css.dataCasa} />}
              {telefone ? null : <Miniatura src={laudo} alt="Primeira página do laudo" className={css.pendurada} />}
              <Folha como="article" nova className={`${css.registro} ${css.registroNovo}`}>
                <div>
                  <h3>Laudo de exames, Laboratório Quelvara</h3>
                  <p className={css.meta}>
                    Enviado hoje, 27/11/2026, por você, Dra. Iolanda Ferraz Quintal, <span className={css.verificado}>verificado</span>.
                  </p>
                  <p className={css.situacao}>
                    <Selo codigo="aguardando_confirmacao" />O leitor deixou 2 valores para você conferir.
                  </p>
                  <div className={css.acoes}>
                    <LinkBotao to="/pecas?quadro=tarefa">Conferir 2 valores</LinkBotao>
                    <Botao variante="contorno">Ver o laudo</Botao>
                  </div>
                </div>
              </Folha>
            </FioItem>
            <ItemDaCasa
              data={['17 out', '2023']}
              titulo="Laudo de exames, Laboratório Quelvara"
              meta="Enviado e conferido pela família em 18/10/2023, ainda sem conferência do médico."
              selo={
                <Selos>
                  <Selo codigo="enviado_pela_familia" />
                  <Selo codigo="conferido" />
                </Selos>
              }
              mini
            />
          </Fio>
        </section>
        {telefone ? null : (
          <div>
            <Folha como="aside" className={css.sobre}>
              <h2>Sobre a criança</h2>
              <Selo tipo="familia" style={{ marginTop: 10 }}>
                Informado pela família
              </Selo>
              <dl>
                <div>
                  <dt>Comunicação</dt>
                  <dd>Frases curtas, com apoio visual.</dd>
                </div>
                <div>
                  <dt>O que acalma</dt>
                  <dd>Fone abafador e um canto calmo.</dd>
                </div>
              </dl>
            </Folha>
          </div>
        )}
      </div>
      <Doca>
        <Nav childId="exemplo" comExames naDoca atual="linha" />
        <LinkBotao to="/pecas" variante="contorno">
          Enviar documento
        </LinkBotao>
      </Doca>
    </CenaDoFio>
  )
}

function ItemDaCasa({ data, titulo, meta, selo, mini }: { data: [string, string]; titulo: string; meta: string; selo: ReactNode; mini?: boolean }) {
  const telefone = useArranjo() === 'telefone'
  return (
    <FioItem className={css.itemCasa} py={telefone ? 12 : 30}>
      {telefone ? null : <FioData principal={data[0]} apoio={data[1]} className={css.dataCasa} />}
      {mini && !telefone ? (
        <Link to="/pecas" data-abre="" tabIndex={-1} aria-hidden="true" className={css.pendurada}>
          <Miniatura src={laudo} alt="" />
        </Link>
      ) : null}
      <Folha como="article" abre className={css.registro}>
        <div>
          <h3>
            <Link to="/pecas" data-abre="">
              {titulo}
            </Link>
          </h3>
          <p className={css.meta}>{meta}</p>
        </div>
        {selo}
      </Folha>
    </FioItem>
  )
}

/** A conferência de maquetes/07-o-fio.html (conferir-c e conferir-t), montada só com as peças. */
function QuadroTarefa() {
  const [valor, setValor] = useState('5,1')
  const [pagina, setPagina] = useState(1)
  const telefone = useArranjo() === 'telefone'
  return (
    <CenaDoFio>
      <Topo
        tipo="tarefa"
        nome={NOME}
        nomeCurto="Benício"
        apoio={telefone ? 'Laudo Quelvara, 19/03/2024' : 'Laudo de exames, Laboratório Quelvara, coleta em 19/03/2024'}
        apoio2="2 páginas, 23 valores lidos"
        voltar={{ para: '/pecas?quadro=casa' }}
      />
      <div className={css.tarefa}>
        <Visor
          className={css.tarefaVisor}
          chave="quadro-tarefa"
          src={pagina === 1 ? laudo : laudo2}
          alt={`Laudo de exames do Laboratório Quelvara, página ${pagina}, como foi enviado`}
          pagina={pagina}
          totalDePaginas={2}
          aoTrocarPagina={setPagina}
          dica="Arraste o papel para ver o resto."
        />
        <div className={css.tarefaColuna}>
          <h2>2 valores para conferir</h2>
          <p>O leitor leu 23 valores nas 2 páginas. Estes 2 ficaram em dúvida: confira com o papel ao lado.</p>
          <Fio x={telefone ? -20 : -36} py={37} entre={16} style={{ marginTop: 20 }}>
            <FioItem estado="aceso">
              <ItemDeConferencia
                daVez
                titulo="Hemoglobina glicada (HbA1c)"
                contagem="1 de 2"
                lido="51 %"
                referencia="4,0 a 5,6 %"
                motivo="O leitor não tem certeza deste número. Confira no laudo."
              >
                <Campo
                  rotulo="Valor que está no laudo"
                  valor={valor}
                  aoMudar={setValor}
                  unidade="%"
                  mascara="numero"
                  largura={200}
                  aoLado={
                    <>
                      <Botao>Guardar</Botao>
                      <Botao variante="neutro" style={{ marginLeft: 'auto' }}>
                        Não é exame
                      </Botao>
                    </>
                  }
                />
              </ItemDeConferencia>
            </FioItem>
            <FioItem>
              <ItemDeConferencia
                titulo="GAMA GT"
                contagem={
                  <>
                    2 de 2, o leitor leu <strong>12 UI/L</strong>
                  </>
                }
                motivo="O leitor não reconheceu o nome deste exame. O valor fica guardado no laudo e não entra nos gráficos de exame."
              >
                <Botao variante="contorno">Guardar sem gráfico</Botao>
              </ItemDeConferencia>
            </FioItem>
            <FioItem estado="semPonto">
              <Folha className={css.semDuvida}>
                <p>
                  <strong>21 valores lidos sem dúvida</strong>
                </p>
                <Botao variante="neutro">Ver</Botao>
              </Folha>
            </FioItem>
            <FioItem estado="futuro" fim py={22} antes={20} className={css.confirmar}>
              <Botao disabled>Confirmar laudo</Botao>
              <span>Faltam 2 decisões</span>
            </FioItem>
          </Fio>
        </div>
      </div>
      <Doca tom="claro">
        <Botao cheio alto disabled>
          Confirmar laudo
        </Botao>
      </Doca>
    </CenaDoFio>
  )
}

/** A lista de crianças no fio de maquetes/60-entrar.html (criancas-c e criancas-t). */
function QuadroCeu() {
  const criancas = [
    ['Leocádia Morvante Isquel', '2 laudos esperam você conferir', 'Saúde, nível tudo'],
    [NOME, '1 laudo espera você conferir', 'Saúde, nível tudo'],
    ['Cassiana Fervel Ostrino', '', 'Saúde, nível tudo'],
    ['Eurico Malvesse Dornal', '', 'Saúde, nível essencial'],
    ['Jacira Olvenda Damarel', '', 'Saúde, nível tudo'],
    ['Odélia Brunsvik Taranel', '', 'Saúde, nível essencial'],
    ['Teodoro Ambrisel Corvanha', '', 'Saúde, nível essencial'],
    ['Vitório Anseles Purdan', '', 'Saúde, nível tudo'],
  ] as const
  return (
    <CeuInteiro
      titulo="Escolha a criança"
      apoio="Você acompanha 8 crianças. Quem tem laudo esperando por você vem primeiro."
      direita={
        <>
          <span>Dra. Iolanda Ferraz Quintal</span>
          <Link to="/sair">Sair</Link>
        </>
      }
    >
      <FioNoCeu x={0} entre={0} py={27}>
        {criancas.map(([nome, pendencia, papel], i) => (
          <CriancaNoFio
            key={nome}
            nome={nome}
            para="/pecas"
            pendencia={pendencia || undefined}
            papel={papel}
            aceso={i === 0}
            fim={i === criancas.length - 1}
          />
        ))}
      </FioNoCeu>
    </CeuInteiro>
  )
}
