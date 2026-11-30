# As peças do fio (`src/ui`)

As peças do sistema aprovado (`web/maquetes/LEIA.md`, `fio.css`, `00-sistema.html`), em React. Importe tudo de `src/ui/index.ts`:

```tsx
import { Botao, Fio, FioItem, Folha, Selo } from '../../ui/index.ts'
```

Para ver todas, em todos os estados: `npm run dev` e abra `/pecas` (só no desenvolvimento). `/pecas?quadro=casa`, `?quadro=tarefa` e `?quadro=ceu` montam as telas de referência de `07-o-fio.html` e a lista de `60-entrar.html` só com estas peças: copie de lá. Com `?parado=1` no endereço, tudo aparece parado (como o `?still=1` das maquetes).

## Regras para quem monta tela

- Cada tela tem o próprio CSS Module e usa só os tokens: cores (`--escuro`, `--forte`, `--tinta`, `--tinta-2`, `--luz`, `--luz-2`, `--campo`, `--linha-campo`...), cantos (`--raio`, `--raio-p`), letras (`--titulo`, `--texto`, `--letra-apoio`...), movimento (`--saida`, `--rapido`). Lista em `src/estilo/gerado/tokens.css` e `src/estilo/tokens.css`. Nunca escreva cor ou canto à mão.
- Telefone é `@media (max-width: 719.98px)`. Para comportamento (não desenho), `useArranjo()` de `src/estilo/arranjo.ts`; lá também `useJanelaBaixa(altura)` (a janela tem até tantos px de altura) e `useAlturaDaJanela()`. Janela baixa do computador é `@media (min-width: 720px) and (max-height: ...)`.
- Teclado do telefone: `useTecladoAberto(telefone)` e `useFolhaAVistaComOTeclado(ref, telefone)` (de `src/estilo/teclado.ts`): com o teclado aberto, a folha da vez sobe até o alto da parte visível. Todo campo leva `enterKeyHint` ("next" até o último, "go" ou "done" no último) e o Enter avança ou envia. O `viewport` do `index.html` tem `interactive-widget=resizes-content` (no Android a janela encolhe com o teclado e a doca sobe acima dele).
- Todo `:hover` vai dentro de `@media (hover: hover) and (pointer: fine)`: no toque, o passar do mouse grudaria no último toque. `:focus-visible` e `:active` ficam fora. A resposta de cada estado está em "A linguagem de interação", abaixo.
- Superfície escura: a classe global `escuro` (o `Ceu` já põe). Dentro dela, botão, selo, fio e foco trocam de cor sozinhos.
- Redonda (título, número grande, 20 px ou mais): `composes: redonda from '../../estilo/comum.module.css';`. Também lá: `soLeitor`, `meta`, `tabular`, `link`.
- Menos movimento: `useMenosMovimento()` de `src/estilo/movimento.ts`. As peças já respeitam.
- Textos comuns (situações, selos, erros por código, recusas, baixar): `src/textos/`. Erro da API: `textoDoErro(erro)` dá `{ titulo, oQueFazer }`; nunca mostre o código. Na escola, `textoDoErro(erro, 'escola')`: código de tela de saúde e falha do leitor viram "o servidor não respondeu", e nenhum texto fala de laudo, exame, valor nem do leitor (o teste de `src/textos` confere cada código).
- Nomes e títulos, em `src/dominio/formatar.ts`: `primeiroNomeDe(nome)` ("Benício"), `comMaiuscula(texto)`, `tituloDoLaudo(laboratorio)` ("Laudo de exames, Laboratório Quelvara") e `laboratorioCurto(laboratorio)` ("Quelvara").

## A linguagem de interação (29/11/2026)

**Regra de uma linha:** a coisa responde no próprio lugar, no tom da peça, em 150 ms (`--rapido`, com `--saida`); nada novo aparece que não seja texto. As peças já respondem assim; a tela herda marcando o que abre, e não escreve o próprio passar do mouse.

| Estado | O que acontece | Onde já vem pronto |
|---|---|---|
| Mouse | Botão: o fundo desce um passo. Folha que abre: a borda escurece (`--borda-que-abre`), o título sublinha (1 px, afastado 4 px), a miniatura do mesmo ponto ganha a mesma borda e o ponto do fio acende (de `--escuro` a `--forte`; no escuro, de `--luz-2` a `--luz`), sem crescer e sem anel. Linha que abre: a folha aparece atrás dela (`--fundo-que-abre` no campo, `--fundo-que-abre-no-escuro` no céu) e o nome sublinha. Link de texto: o sublinhado vai de 1 a 2 px, nunca troca de cor. Aba e botão de texto do topo: o fundo acende um tom | `Botao`, `Folha abre`, `linhaQueAbre` e `link` (`estilo/comum.module.css`), `Nav`, `Conta`, `Voltar`, `CriancaNoFio`, `BarraDeAnos`, o filtro da `Constelacao` |
| Foco pelo teclado | O mesmo que o mouse, mais o contorno de 2 px `--forte` (no escuro, `--claro`), afastado 2 px. Folha e linha inteiras levam o contorno na folha, não no link. Nunca mais fraco que o mouse | as mesmas |
| Dedo (apertado) | O botão desce 1 px. Folha, linha, aba e botão de texto mostram o estado do mouse na hora (sem transição de entrada) e voltam em `--rapido`; a folha branca ainda ganha o fundo `--fundo-apertado`. Sem o destaque azulado do navegador (`estilo/base.css` tira de tudo) | as mesmas |
| Desligado | `--campo-2` com texto `--tinta-2`, cursor normal, e sempre uma frase ao lado dizendo o que falta ("Faltam 2 decisões") | `Botao disabled` |
| Andando | O botão mantém a cor da variante, troca o rótulo pelo gerúndio ("Guardando") e fia o fio embaixo dele; cursor de espera; `aria-busy` e `aria-disabled` para o leitor de tela. A tela que espera mostra o fio sendo fiado, nunca um brilho em laço | `Botao carregando`, `FioItem fiando` |
| Feito | Uma frase no lugar onde a coisa aconteceu, em `--tinta`, peso 600 ("Guardado às 14h20."), lida pelo leitor de tela (`role="status"`). Nunca aviso solto no canto, cor de sucesso ou ícone. Tarefa inteira (confirmar o laudo) fecha com o fio puxando a pipa | `usePuxarAPipa`; a frase é da tela |
| Entra no lugar | Opacidade de 0 a 1 e sobe 4 px, em `--rapido` (classe `entra` de `estilo/comum.module.css`). A folha que sobe do pé no telefone leva `--folha-sobe` (.22 s). Nunca se anima altura | `entra`, `Dialogo` |

**Como a tela usa:**
- **Folha que abre** (a folha inteira leva a outra tela, como o registro da linha do tempo): `<Folha abre>` e o link do título com `data-abre`. O `::after` do link cobre a folha (a área do clique); botão dentro da folha fica por cima (`position: relative; z-index: 1`). A miniatura pendurada no mesmo `FioItem` responde junto se estiver num link com `data-abre` (`tabIndex={-1}` e `aria-hidden`: a folha já leva ao mesmo lugar). O ponto do fio acende sozinho. A folha `nova` mantém a borda Petróleo.
- **Linha que abre** (sem folha: a linha de exame, a criança no céu): `composes: linhaQueAbre from '../../estilo/comum.module.css'` no elemento da linha (nunca no `FioItem`, que usa `::before` e `::after` para o fio), e o link com `data-abre` (o `::after` dele cobre a linha). Se a linha é o próprio link, ponha `data-abre` nela e `data-nome` no nome, que é o que sublinha. A folha passa `--folga-da-linha` (12 px) de cada lado sem mexer no texto. Linha sobre papel branco: defina `--fundo-que-abre: var(--fundo-apertado)` na lista.
- **Link de texto**: `composes: link from '../../estilo/comum.module.css'`.
- **Ponto do fio**: qualquer `[data-abre]` dentro de um `FioItem` acende o ponto dele no mouse, no foco e no dedo (só o item mais de dentro). Nada a fazer além de marcar o link.
- **Tokens da interação** (`estilo/tokens.css`): `--borda-que-abre`, `--fundo-que-abre`, `--fundo-que-abre-no-escuro`, `--fundo-apertado` (nomes para cores que já existem) e `--folha-sobe`.

**Não fazer:** aviso solto no canto; cor ou ícone de sucesso; dica ao passar o mouse no selo, no nome de quem enviou ou na estrela; folha ou miniatura crescendo ("levantar", zoom); barra deslizando entre as abas; esqueleto com brilho em laço; acender a estrela da constelação no mouse ("acesa" quer dizer "você"); pulso, brilho ou fio seguindo o mouse; animar altura; ripple ou cursor próprio. Nada de sombra, degradê, emoji, ícone decorativo ou pílula.

## A moldura (`src/moldura`)

- Toda rota `/c/:childId/...` já vem dentro de `CasaDaCrianca`: topo certo para a rota (grande, seção ou tarefa), navegação, conta e doca do telefone. A tela só desenha o conteúdo, que vai dentro de `<main>`. **O topo tem o `h1` (o nome da criança): a tela começa no `h2`.**
- **O quadro de 1440 px (desde 29/11/2026).** Tudo o que não é fundo fica num quadro de até 1440 px, centrado (`--quadro`, em `estilo/tokens.css`): o conteúdo do topo (a peça `Topo` põe um `div` com `data-quadro` dentro do céu), o `<main>` da moldura e o conteúdo das telas de céu inteiro (`CeuInteiro`). O céu e o campo continuam de ponta a ponta; numa janela mais larga crescem só as margens de fora, iguais dos dois lados. Dentro do quadro, toda conta é a das maquetes (1440) e nada cresce além do que elas definem. Posição absoluta conta do canto do quadro. Elemento fixo (a barra de anos) soma a margem de fora: `left: calc((100% - min(100%, var(--quadro))) / 2)`. Medida em x de uma tela conta da borda do `<main>`, não da janela.
- **Uma borda direita por tela.** O corpo termina a 40 px da borda do quadro, a mesma borda do texto da última saída da conta no topo.
- `useAjustarTopo({ ... })` (de `moldura/topoDaCasa.ts`) diz ao topo, com dados simples: `apoio` e `apoio2` (contexto da tarefa; com uma linha só, o nome desce para o meio do topo), `aviso: { texto, textoCurto, para }` (link do topo encolhido; `textoCurto` no telefone, onde ele divide a linha com "Conta"), `enviar` (`principal`, `contorno` quando o principal da tela é outro, como "Conferir 2 valores", ou `oculto` quando a tela já tem o envio como principal, como "Enviar o primeiro documento"; vale no topo e na doca), `dica` (a frase à esquerda da constelação, no topo grande do computador), `voltar`, `acaoDaDoca` (escola), `constelacaoFiltra`, `xDoFio`, `recuoDoFio` e `naJanela` (no computador a tela ocupa exatamente a altura da janela e rola por dentro: a moldura tira o respiro do pé). O filtro escolhido sai de `useFiltroDaConstelacao()`.
- **Altura e rolagem (valem em toda tela, em 1920 x 900, 1536 x 730, 1440 x 900, 1366 x 650, 390 x 844 e 360 x 640; `e2e/arranjo.spec.ts` confere).**
  - A página só rola quando o conteúdo passa da janela e acaba logo depois dele. No computador o respiro do pé é de 32 px, medido (`useRespiroDoPe`, na moldura): quando o conteúdo cabe na janela, o respiro é só o que sobra até o pé, e a página não rola nem uns pixels por causa dele. No telefone, 16 px mais a altura da doca (a peça `Doca` reserva só a altura dela). Nas telas de céu inteiro, 24 px que encolhem com a janela baixa.
  - Nada soma altura por conta própria: nada de `min-height` maior que a janela, altura fixa de coluna, desenho que mede a própria página. O fio de entrada vai só até o alto da lista. O fio que "continua" até o pé (400 px abaixo do último item) é recortado pela moldura (`.casa { overflow-y: clip }`) e pelas telas de céu (`.tela`): fio que continua só dentro de quem recorta.
  - Uma barra de rolagem por tela. Seção (linha do tempo, Exames, escola) nunca tem parte que rola por dentro. A coluna ao lado da linha do tempo acompanha a página: `position: sticky` com o `top` medido (`useColunaPresa`, em `telas/linha-do-tempo/rolagem.ts`); se cabe na janela, fica presa embaixo do topo encolhido; mais alta que a janela, rola com a página e para quando o pé dela aparece.
  - O laudo, a conferência e o registro aberto (computador) ocupam exatamente a altura da janela embaixo do topo (`naJanela`): o papel vai até 20 px do pé, e o papel e a coluna rolam cada um por dentro. A ação do fim ("Confirmar laudo", "Conferir também", "Registrar tipo e data", "Enviar outro arquivo") fica presa no pé da coluna enquanto ela rola, sempre à vista, com um fio de 1 px separando do que rola (classes `pe` e `acoesNoPe` de `telas/enviar/enviar.module.css`). Parte que rola por dentro entra na ordem do teclado só quando rola: `useRolaPorDentro(ref, ligado)` (de `estilo/rolagem.ts`) diz quando, e ela ganha `tabIndex={0}`, `role="region"` e um nome.
  - Telas de tarefa (entrar e os passos dela, criar, enviar, observação, registro à mão, escrever o cartão): o campo e o botão principal aparecem inteiros sem rolar, em todos os tamanhos. A entrada não rola nada em 1366 x 650 nem em 1280 x 620.
  - Telefone: nada fica atrás da doca, em nenhum estado, nem com a página rolada até o fim. A sobra de altura vai para quem precisa dela (o papel da conferência cresce de 206 até 450 px; o do registro, de 256 até 480; o campo de texto do cartão e da observação), nunca para vazio. No telefone baixo (até 700 px de altura) os respiros de cima da conferência apertam, para o campo da vez ficar acima da doca.
  - Nenhuma rolagem de lado. O que tem altura fixa (o gráfico de Exames, o alto do céu, o campo de texto) encolhe com a altura da janela.
- `useFioDaCasa()` dá `{ x, recuo }`: o `x` para `<Fio x={x}>` e o recuo do conteúdo de cada item, para a sua lista receber o fio que sai da pipa (computador, no quadro: fio em 168 no topo grande, 72 em Exames, 736 nas tarefas, 140 na escola; o conteúdo começa 84, 32, 36 e 28 à direita dele; telefone: fio em 28, conteúdo em 48).
- `useFioDaColuna(ligado, deslocamento)` (de `moldura/topoDaCasa.ts`) mede, no computador, onde o fio de uma coluna de tarefa passa no quadro (a borda esquerda da coluna mais o deslocamento, -36). Dê `ref={coluna}` à coluna (ou à lista do fio dela) e passe `xDoFio: x` ao `useAjustarTopo`: a pipa cai no fio em qualquer largura. O laudo, a conferência, o registro aberto e o cartão usam o mesmo grid (papel até 660 px, vão de 72, coluna até 628) e a mesma medida: ir de um ao outro não mexe na pipa nem no papel.
- A navegação só existe com mais de uma seção: quem não vê Exames (nível essencial) fica sem ela, no topo e na doca; a escola também. A constelação mostra os nomes de `usePessoas` só para a família e a saúde nível tudo, e só nome de verdade (sem "Alguém" nem "Responsável" solto); para a escola e o nível essencial, só "Família", "Saúde", "Escola", com "Você" na estrela acesa.
- A escola que digita o endereço de uma tela de saúde (`/c/:childId`, Exames, um laudo) lê "não encontramos", como num endereço que não existe; a lista de crianças leva ela à tela da escola.
- `useSessao()` dá `{ eu, criancas }`; `useCriancaDaRota()` dá `{ childId, crianca, perfil }` (`perfil.papel`: `responsavel`, `profissional` com `nivel`, `escola`...). A `Guarda` já levou quem não pode ver a rota para a tela certa.
- `Carregando` (com `texto`) mostra o fio chegando a um ponto que pulsa. `TelaDeFalha` e `NaoEncontrado` tomam a tela inteira, sobre o céu, e só servem fora da casa da criança.
- `FalhaNaBusca` (de `moldura/FalhaNaBusca.tsx`): a busca da tela falhou, dentro da casa. O fio desce até um ponto vazado com a folha da falha: `titulo` ("Não deu para buscar os exames"), `erro`, `aoTentarDeNovo`, `tentando`, `contexto` (uma frase depois do que houve; com ela, o que fazer vai ao lado do botão), `naoEncontradoLevaAsCriancas`, `cabecalho`. Na escola, o texto sai sozinho sem palavra de saúde. `FolhaDaFalha` é só a folha, para a tela que desenha o próprio fio (a linha do tempo).
- `BotaoDeBaixar` (de `moldura/Baixar.tsx`): o botão que baixa (`oQue`: o laudo ou a linha do tempo, `rotulo`, `titulo`) e a folha do código do dia por cima da tela. A conversa é uma só (`useBaixarComCodigo`): tenta baixar; sem o código de hoje, manda o SMS uma vez; conta os 5 erros; trata downloads parados e muitos pedidos. Exames usa a mesma conversa e mostra no balão do valor (`telas/exames/Baixar.tsx`).
- Telas de céu inteiro (entrar, crianças, criar, aguardando, sair, "não encontramos") usam `CeuInteiro`; elas ficam fora da `CasaDaCrianca`.

## As peças

### Botao, LinkBotao
Botão do sistema. `variante`: `principal` (um por tela), `contorno`, `neutro`; `cheio`, `alto` (48 px), `compacto` (36 px; 44 no telefone); `carregando` com `textoCarregando` (andando: continua com o foco e com a cor da variante, fia o fio embaixo do rótulo, não aceita outro clique, e o leitor de tela ouve `aria-busy` e `aria-disabled`, mesmo que quem chama mande o próprio `aria-disabled`); `disabled`. No mouse o fundo desce um passo; no dedo, desce 1 px; o rótulo não se seleciona com dois toques. `LinkBotao` é o mesmo desenho num `Link` do roteador (`to`). Todo "voltar" de dentro de uma seção (como "Voltar para todos os exames", no gráfico) é um `LinkBotao` neutro e compacto no alto, antes do título e alinhado com ele: nunca um texto sublinhado solto.
```tsx
<Botao onClick={guardar} carregando={salvando} textoCarregando="Guardando">Guardar</Botao>
<Botao variante="neutro">Não é exame</Botao>
<LinkBotao to={`/c/${childId}/enviar`} variante="contorno">Enviar documento</LinkBotao>
```

### Campo, CampoDeCodigo
Campo de uma linha, controlado. `rotulo` (sempre visível, em cima), `valor`, `aoMudar(texto)`, `unidade`, `ajuda`, `erro` (texto; a caixa engrossa e o leitor de tela ouve), `nota` (anunciada sem interromper: "Será guardado como..."; a região de status fica sempre na página, vazia sem nota, para o leitor de tela ouvir a que chega), `mascara`: `data` (põe as barras), `codigo` (6 números), `numero` (teclado com vírgula); `largura` (só no computador), `aoLado` (botões na mesma linha; no telefone quebram para baixo), `grande`, `ref`. `CampoDeCodigo` é o campo do SMS (`grande` na entrada). Para a data, `dataDigitadaParaIso('19/03/2024')` devolve `'2024-03-19'` ou `null`.
```tsx
<Campo rotulo="Valor que está no laudo" valor={v} aoMudar={setV} unidade="%" mascara="numero" largura={200}
  aoLado={<Botao>Guardar</Botao>} erro={falha && <><strong>Não deu para saber se foi guardado.</strong> Tente de novo.</>} />
<Campo rotulo="Data da coleta" valor={d} aoMudar={setD} mascara="data" largura={200} />
```

### CampoDeTexto
Texto longo que cresce até um limite e rola. `limite` mostra o contador "77 de 1.000" (conta como o back: sem os espaços das pontas) e, passado o limite, diz sozinho quanto passou. `erro` para outros problemas.
```tsx
<CampoDeTexto rotulo="Observação" valor={texto} aoMudar={setTexto} limite={1000} />
```

### Selo, Selos
Etiqueta de canto pequeno. `codigo` (um `SeloDoRegistro` do modelo: o texto e o desenho saem de `src/textos/selos.ts`) ou `tipo` (`aconferir`, `conferido`, `lendo`, `familia`, `manual`, `naoConfirmado`) com o texto. "Aguardando confirmação" leva o ponto vazado; "Conferido", o cheio. `Selos` alinha vários.
```tsx
<Selos>{registro.selos.map((s) => <Selo key={s} codigo={s} />)}</Selos>
<Selo tipo="familia">Informado pela família em 20/11/2026</Selo>
```

### Folha, Papel, Miniatura, Ficticio
`Folha`: papel branco pousado no campo (`nova` para borda Petróleo; `abre` quando a folha inteira leva a outra tela, com o link do título marcado `data-abre`: ver "A linguagem de interação"; `como` escolhe o elemento: `article`, `section`, `aside`, `form`, `li`). O padding é da tela. `Papel`: a página do laudo. `Miniatura`: a primeira página (48 x 68, pendurada no ponto; `grande` 98 x 135; `src={null}` mostra o papel vazio). `Ficticio`: "Só dado fictício" (toda tela leva; o topo já traz).
```tsx
<Folha como="article" nova className={css.registro}>...</Folha>
<Link to={destino} data-abre="" tabIndex={-1} aria-hidden="true" className={css.pendurada}><Miniatura src={registro.miniatura} alt="" /></Link>
<Folha como="article" abre className={css.registro}><h3><Link to={destino} data-abre="">{registro.titulo}</Link></h3>...</Folha>
```

### Aviso
O sistema falando: `tom` `falha` (o que houve e o que fazer; o leitor de tela ouve na hora), `pergunta` (com `acoes`: "É 51 mesmo?") ou `nota` (sem interromper). `titulo` é a primeira frase, em negrito. Sem cor de erro.
```tsx
<Aviso tom="pergunta" titulo="É 51 mesmo?" acoes={<><Botao>Sim, guardar 51 %</Botao><Botao variante="neutro">Escrever de novo</Botao></>}>
  Foi este o número que o leitor deixou em dúvida.
</Aviso>
```

### Fio, FioItem, FioData, FioPasso
O fio em fluxo. `Fio`: a lista; `x` é a distância do fio até a borda esquerda da lista (pode ser negativa), `py` a altura do ponto no item (meio da linha do título; padrão 30), `entre` o vão (padrão 14), `continua` (o fio segue até o fim da tela), `recebeAEntrada` (padrão sim: o fio que sai da pipa chega aqui; num segundo fio da tela, `false`). `FioItem`: `estado` `normal`, `aceso` (um por tela; o ponto pulsa três vezes quando o fio chega, uma vez por ponto: a lista que muda depois não faz o mesmo ponto pulsar de novo), `futuro` (vazado), `semPonto`, `fiando` (a página em leitura; dê `antes={48}` ou mais; `jaFiado` depois de 30 s); `fim`; `py`, `antes`, `depois` por item. A ponta desce de uma vez quando a tela abre e continua quando a lista cresce; com menos movimento, tudo aparece inteiro. `FioData`: a data ao lado do ponto (`principal` em Redonda 24, `apoio`; a tela dá `left` e `width`). `FioPasso`: um passo sem cartão (`titulo`, `detalhe`). Num fundo que não é o campo, defina `--fundo-do-fio` (o miolo do ponto vazado).
```tsx
const { x, recuo } = useFioDaCasa()
<Fio x={x} continua>{registros.map((r) => <FioItem key={r.documentId} estado={r === daVez ? 'aceso' : 'normal'} style={{ paddingLeft: recuo }}>...</FioItem>)}</Fio>
<FioItem estado="futuro" fim py={22}><Botao disabled>Confirmar laudo</Botao></FioItem>
```

### CenaDoFio, FioEntrada, usePuxarAPipa
`CenaDoFio` é a região onde o fio desce e mede os trechos (a `CasaDaCrianca` e o `CeuInteiro` já são cenas; use só numa tela fora delas). Ela desenha sozinha o fio de entrada, da pipa marcada (`<Pipa pontaDoFio />`) até a primeira lista que recebe a entrada. `FioEntrada` com `d`, `fundo`, `largura` e `altura` é para a tela que desenha a própria entrada (em Exames a curva vira o eixo do tempo: dê `recebeAEntrada={false}` às listas). `usePuxarAPipa()` devolve a função do fecho: ao confirmar o laudo, o ponto do fim fecha e a pipa sobe 6 px e volta.
```tsx
const puxar = usePuxarAPipa()
await confirmar.mutateAsync(pedido); puxar()
<FioEntrada d={caminhoDoEixo} fundo={108} largura={1440} altura={400} />
```

### Pipa, PalavraDaMarca, DesenhoDaEstrela
A marca como máscara na cor do texto (o desenho vem de `identidade/marca`). `altura` em px, ou no CSS da tela. `pontaDoFio` marca a pipa de onde o fio de entrada sai.
**O eixo da marca:** onde a palavra e a pipa aparecem juntas (o topo grande e as telas de céu inteiro), a pipa fica centrada debaixo da palavra, no mesmo eixo vertical, como no logotipo vertical (`identidade/marca/svg/sanduleak-vertical.svg`). Nas telas de céu inteiro do computador, a palavra tem a largura da pipa grande (as duas bordas alinhadas). Faça a conta pelas proporções (palavra 884,85 por 150,32; pipa 236 por 408,5), como em `topo.module.css`; a ponta da pipa muda de lugar junto, e a cena refaz o caminho do fio de entrada sozinha.
```tsx
<Pipa altura={64} pontaDoFio className={css.pipa} />
<PalavraDaMarca altura={18} />
```

### Ceu
O campo escuro com o céu de estrelas pequenas (`estilo/gerado/ceu.css`). `anda` (só no topo grande e nas telas de céu inteiro), `como` (elemento), `fundo` (outra cor de fundo). O elemento precisa de `position` e `overflow: clip` (o céu que anda passa da borda).
```tsx
<Ceu como="section" anda className={css.ceu}>...</Ceu>
```

### Constelacao
Quem cuida: família, saúde e escola. `estrelas` (`Record<Grupo, 'acesa' | 'presente' | 'apagada'>`, de `usePessoas`), `quem` (texto embaixo de cada nome; grupo que não vier fica só com o nome, e o leitor de tela ouve o estado; sem `quem`, o estado em texto embaixo de todos), `forma` `caixa` (440 x 200) ou `linha` (telefone, 282 x 64, só nomes), `reduzida` (a 0,7 no topo grande, rótulos maiores), `viva` (entrada: as estrelas nascem e respiram), `filtro` (`{ escolhido, aoEscolher }`: os rótulos viram botões, e a área de cada botão cobre também a estrela do grupo, sem desenho; no mouse, no foco e no dedo o rótulo acende e o nome sublinha, e a estrela não muda). `quemCuida(pessoas, comNomes)` (de `moldura/quemCuida.ts`) monta o `quem`: com nomes, só quem tem nome para quem olha; sem nomes (escola e nível essencial), só "Você".
```tsx
<Constelacao estrelas={pessoas.estrelas} quem={quemCuida(pessoas)} viva />
```

### Topo
O topo escuro. A `CasaDaCrianca` já monta; use direto só fora dela. O céu vai de ponta a ponta e o conteúdo fica no quadro de 1440 px (`data-quadro`). `tipo` `grande` (176 px; 152 na janela do computador com menos de 704 px de altura, com a pipa menor no eixo da palavra, o nome em 34 px e a constelação a 0,6 com os rótulos ainda em 13 px; encolhe ao rolar para o curto de 108, preso no alto), `secao` ou `tarefa` (108 px; 84 no telefone). **A linha de cima é igual em todo topo**: a navegação e a conta à direita, numa linha de 40 px com o meio em y = 31 (o meio da palavra da marca), o texto da última saída a 40 px da borda do quadro; trocar de seção não mexe nas abas. No topo grande, a palavra da marca fica à esquerda nessa linha; no de tarefa, "Voltar" (à esquerda) e "Só dado fictício" (ou a conta, na escola) ficam nela. No telefone a conta fica no alto à direita com o meio em y = 26, em toda tela. O topo curto continua sem a palavra da marca (a pipa é a marca ali); `nome` (o `h1`), `nomeCurto` (telefone), `apoio`, `apoio2` (sem ela, o nome e a linha de contexto descem para o meio), `nav`, `conta`, `acao`, `aviso`, `apoioEncolhido` (a linha embaixo do nome no topo encolhido: "9 anos", "Página da escola"), `dica` (a frase à esquerda da constelação, computador), `constelacao`, `voltar: { para, texto }`, `xDoFio` (também a vertical da pipa no topo encolhido), `encolhe`.
```tsx
<Topo tipo="tarefa" nome={crianca.nome} nomeCurto="Benício" apoio="Laudo Quelvara, 19/03/2024" voltar={{ para: `/c/${id}` }} />
```

### Nav, Conta, FolhaDaConta, Voltar, Doca
`Nav`: Linha do tempo e Exames (`childId`, `comExames`, `naDoca`), como abas de texto com 40 px de área de clique (44 na doca; sem "Enviar documento" ao lado, as duas dividem a doca inteira); a atual leva uma barra de 2 px na cor do texto, assentada na borda de baixo da aba; as outras acendem o fundo ao passar o mouse e têm foco visível. `Conta`: "Só dado fictício" (etiqueta chapada, menor que os controles, sem borda: não parece botão), quem usa, um fio de 1 px, e "Crianças" (com mais de uma) e "Sair" como botões de texto da mesma altura e do mesmo passar do mouse das abas; no telefone, "Conta" (o mesmo botão de texto) abre a `FolhaDaConta`. Os controles do topo são um conjunto só: sem ícone, sem pílula, sem sombra. `Voltar`: o botão de contorno do computador (`forma="botao"`) ou o "Voltar" de texto do telefone (`forma="texto"`, o mesmo botão de texto do topo). `Doca`: a barra presa ao pé, só no telefone; `tom="escuro"` (seções; a moldura já põe) ou `tom="claro"` (a ação da tarefa, presa no fio por um ponto; `ponto` muda o estado). Ela reserva a altura dela no fim da página (o respiro de 16 px é da moldura). Toda tarefa do telefone põe a ação principal na doca clara, inclusive "Registrar tipo e data" (o Enter da data também registra, para quando o teclado cobre a doca).
```tsx
<Doca tom="claro"><Botao cheio alto disabled={faltam > 0}>Confirmar laudo</Botao></Doca>
```

### Visor
O papel do laudo. **No computador, abre com a página inteira na largura da janela do visor, do alto** (todas as colunas do laudo à vista; pedido do Arthur em 29/11/2026), e acompanha a janela que muda de tamanho até a pessoa mexer; "Página inteira" volta a esse jeito e fica desligado quando já se está nele. No telefone abre em tamanho de leitura (694 px de lado a lado), no alto à esquerda: ali a página inteira na largura da tela fica ilegível. A pessoa arrasta (mouse e dedo), rola, faz pinça, usa as setas, + e -, Home (volta ao jeito como abre); "Mais longe", "Mais perto", "Página inteira" (computador) ou "Tela cheia" (telefone) e a troca de página ficam na barra embaixo do papel. A conta (onde o papel fica, até onde anda, como abre) é `visor/conta.ts`. No telefone a barra cabe numa linha: um botão de tamanho só, que alterna entre "Mais perto" (no tamanho de leitura) e "Mais longe" (depois de chegar perto); com troca de página, só a página e "Tela cheia" (o tamanho fica na tela cheia e na pinça). A posição de cada página fica lembrada pela `chave` (o documento). Nada é marcado no papel. Props: `src` (nulo enquanto chega), `alt`, `pagina`, `totalDePaginas`, `aoTrocarPagina`, `chave`, `dica`, `falha`, `rodapeDaTelaCheia` (o campo da vez, na tela cheia do telefone). O tamanho da janela é da tela (`className` com `height`).
```tsx
const imagem = useImagemDaPagina(documentId, pagina)
<Visor className={css.visor} chave={documentId} src={imagem.data ?? null} alt="Laudo do Laboratório Quelvara, como foi enviado"
  pagina={pagina} totalDePaginas={doc.totalDePaginas ?? 1} aoTrocarPagina={setPagina} dica="Arraste o papel para ver o resto." />
```

### Dialogo
Folha por cima da tela, com o foco preso dentro (janela modal do navegador), Esc fecha e o foco volta para onde estava; se quem abriu saiu da tela, o foco vai ao conteúdo da página (`#conteudo` ou o `main`), nunca ao alto do documento. No telefone fica presa ao pé. `aberto`, `aoFechar`, `titulo` (o `h2`), `acoes`, `comFicticio` (padrão sim), `fechaNoVeu` (desligue se fechar sem querer perderia o que foi digitado).
```tsx
<Dialogo aberto={baixando} aoFechar={() => setBaixando(false)} titulo="Baixar o laudo de 12/08/2024"
  acoes={<><Botao onClick={baixar}>Confirmar e baixar</Botao><Botao variante="neutro" onClick={() => setBaixando(false)}>Cancelar</Botao></>}>
  <CampoDeCodigo rotulo="Código do SMS" valor={codigo} aoMudar={setCodigo} /></Dialogo>
```

### ItemDeConferencia
Um valor em dúvida (vai dentro de um `FioItem`). `titulo`, `nivel` (`h2` ou `h3`), `contagem` ("1 de 2"), `lido` ("51 %"), `referencia` (o texto impresso, nunca interpretado), `rotuloDaReferencia`, `motivo`, `daVez` (borda Petróleo), e o campo e os botões como filhos. No telefone o título vira Inter 16.
```tsx
<FioItem estado="aceso"><ItemDeConferencia daVez titulo={item.nome} contagem="1 de 2" lido="51 %" referencia="4,0 a 5,6 %"
  motivo="O leitor não tem certeza deste número. Confira no laudo."><Campo ... /></ItemDeConferencia></FioItem>
```

### BarraDeAnos
Os anos já carregados, presos no alto da lista (abaixo do topo encolhido): `anos` (`{ ano, href }`, com âncora para o separador no fio), `atual`, `presaEm` (padrão 108), `recuo`.
```tsx
<BarraDeAnos anos={[{ ano: '2024', href: '#ano-2024' }, { ano: '2023', href: '#ano-2023' }]} atual="2023" recuo={252} />
```

### CriancaNoFio
Uma criança na lista do fio, sobre o céu (`60-entrar.html`, criancas-c): a linha inteira é o link, e responde como toda linha que abre (a folha aparece num tom acima, o nome sublinha, o ponto do fio acende). `nome`, `para`, `pendencia`, `papel`, `aceso` (o primeiro da fila), `fim`, e as props do `FioItem`.
```tsx
<Fio x={0} entre={0} py={27}>{lista.map((c, i) => <CriancaNoFio key={c.id} nome={c.nome} para={casaDaCrianca(c) ?? '/criancas'}
  papel="Saúde, nível tudo" aceso={i === 0} fim={i === lista.length - 1} style={{ paddingLeft: 32 }} />)}</Fio>
```

### CeuInteiro, FioNoCeu, ItemNoCeu, PassoNoCeu, TarefaNoCeu, ConstelacaoNoCeu
A tela inteira de céu, sem criança aberta (entrar, crianças, criar, aguardar, sair, "não encontramos"): palavra da marca (com a largura da pipa grande, em cima dela), "Só dado fictício" e o que vier em `direita` (quem usa, separado por um fio de 1 px de "Sair" ou "Voltar", que são o botão de texto do topo), pipa grande, `titulo` (o `h1`; `tituloEhH1={false}` quando o h1 é o da folha, como em "Entrar"), `apoio`, `noAlto`, `constelacao`, `arranjo` (`padrao`, `criar` com pipa e título menores, `espera` com o nome da criança no título), `anda`, `emFoco`, `presa` (o alto preso e só a lista rola) e `nomeDaPagina` (o título da aba; padrão: o título). O escuro fica só onde há texto sobre o céu: a folha branca pendurada no fio (`TarefaNoCeu`) não herda botão nem rótulo da versão escura. Janela baixa: as medidas do alto (pipa, palavra, título, respiros, a folha da vez e o campo do código) encolhem em linha reta com a altura da janela, de 900 a 620 px no computador e de 844 a 640 no telefone (`--aperto`, em `ceuInteiro.module.css`; o miolo das folhas usa a mesma variável). Abaixo de 801 px de altura, cada passo de texto vira uma linha só (título e detalhe lado a lado) e o pé encolhe até sumir em 620 px: a entrada e os passos dela não rolam nada em 1366 x 650 nem em 1280 x 620, e no telefone de 360 x 640 o primeiro campo e o botão principal ficam à vista. Em criar, abaixo de 821 px a constelação entra reduzida (`ConstelacaoNoCeu reduzida`) e os respiros da folha encolhem: o botão de enviar cabe sem rolar. A composição não muda. A palavra e a conta ficam na linha de cima, com o meio em y = 31 (26 no telefone), como no topo da casa da criança. Na lista de crianças, o alto fica preso (só a lista rola) quando as crianças não cabem na janela de agora (`cabemNaJanela`, em `telas/criancas/regras.ts`). No corpo, o fio é `FioNoCeu` (pontos claros), com `PassoNoCeu` (um passo de texto, feito ou futuro), `ItemNoCeu` (um item claro, como as ações de "não encontramos") e `TarefaNoCeu` (o passo da vez, em papel branco). `ConstelacaoNoCeu` é a constelação viva da entrada.
```tsx
<CeuInteiro titulo="Escolha a criança" apoio="Você acompanha 8 crianças." direita={<><span>Dra. Iolanda Ferraz Quintal</span><Link to="/sair">Sair</Link></>}>
  <FioNoCeu x={0} entre={0} py={27}>{lista.map((c) => <CriancaNoFio key={c.id} ... />)}</FioNoCeu>
</CeuInteiro>
```

### LinhasDoSobre, trechosDoSobre
O texto do cartão "Sobre a criança" como a família escreveu, o mesmo na linha do tempo, na prévia de quem escreve e na tela da escola: `linhas` (as `LinhaDoSobre` que o adaptador já separou em "Título: texto"), `className`, `classeDoTexto` (o parágrafo de uma linha sem título). Linhas com título seguidas viram uma lista (`dl`, título em `dt`, texto em `dd` começando em maiúscula); linha sem título, um parágrafo. A letra é da tela. `trechosDoSobre(linhas)` dá os trechos, para quem precisar arrumar antes (a escola põe a crise primeiro).
```tsx
<LinhasDoSobre linhas={crise} className={css.crise} />
<LinhasDoSobre linhas={resto} className={css.resto} classeDoTexto={css.livre} />
```

### SoLeitor
Texto só para o leitor de tela (o que a tela diz com desenho).
```tsx
<SoLeitor>Ponto aceso: este laudo espera você.</SoLeitor>
```

## De onde vem o que não é escrito à mão

`npm run marca` (`scripts/copiar-marca.mjs`) copia de `identidade/marca` e de `web/maquetes` as fontes e os ícones (para `public/`), o desenho da pipa, da estrela e da palavra, as cores e os cantos (`src/estilo/gerado/tokens.css`, `marca.css`) e o céu (`gerado/ceu.css`). `npm run conferir-marca` falha se alguma cópia estiver desatualizada. Nada em `src/estilo/gerado/` é editado à mão.
