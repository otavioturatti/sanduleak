# O código do front: plano e contratos entre as partes

Em 28/11/2026 o Arthur aprovou as maquetes do fio e mandou construir tudo, rodando integrado no computador ("pode meter bala e fazer tudo e deixar prontinho rodando tudo integrado local que depois subimos pro git"). Este arquivo é o contrato entre quem escreve cada parte. As telas vêm das maquetes de `web/maquetes/` (leia `maquetes/LEIA.md` e `maquetes/revisao/rodada-2.md`); aqui fica só o que o código precisa combinar.

Ajustes que ele pediu junto com a aprovação, e que valem para o código:
- O topo grande da casa da criança encolhe para 176 px no computador e 176 px no telefone (era 280 e 248). Desde 29/11/2026, na janela do computador com menos de 704 px de altura, ele tem 152 px.
- A miniatura da primeira página fica pendurada no ponto de cada laudo da linha do tempo (a ideia do "varal" virou o padrão).
- O céu descendo pela coluna da direita não entra.
- Escolher a criança é a lista no fio (proposta A): uma pipa, um fio, cada criança um ponto, quem tem laudo esperando primeiro.

## Como roda

- `npm run dev` sobe o Vite; `npm run duplo` sobe o servidor falso. Os dois juntos são o aplicativo "integrado local". O back de verdade (pasta `backend/` das branches `kristina` e `dev`) entra trocando o alvo do proxy (`SANDULEAK_API`); o passo a passo, com Docker, está em `web/LEIA.md` ("Front e back juntos"). Nenhum fluxo de tela foi conferido contra ele ainda.
- O contrato (`contrato/`) está travado no commit `d4f1cdb` do back (`contrato/fonte.json`); `npm run conferir-fonte` acusa o que mudar no back depois dele.
- As portas vêm de variável de ambiente, para vários agentes testarem ao mesmo tempo: `PORTA_FRONT` (padrão 5173) e `PORTA_DUPLO` (padrão 8180). O Vite, o servidor falso e o Playwright leem as duas.
- `npm run conferir` (tipos, testes, travessão, regras do sistema, cópias da marca, fonte do contrato) e `npm run e2e` têm de passar no fim. No PowerShell, `npm.cmd`.

## Pastas e donos

| Pasta | O que é | Dono |
|---|---|---|
| `contrato/`, `duplo/`, `src/api/`, `e2e/apoio/`, `vite.config.ts`, `playwright.config.ts` | Os dados: contrato, servidor falso, porta HTTP, adaptadores, modelos de tela e consultas | Agente "dados" |
| `src/estilo/`, `src/ui/`, `src/moldura/`, `src/textos/`, `src/rotas.tsx`, `src/main.tsx`, `index.html`, `public/`, `scripts/` | A cara e a moldura: tokens, peças, sessão, guarda, rotas | Agente "peças" |
| `src/telas/<fluxo>/` e `e2e/<fluxo>.spec.ts` | Uma pasta por fluxo | Um agente por fluxo |

Ninguém edita a pasta de outro. Quem precisar de uma peça ou de um dado que não existe cria dentro da própria pasta e avisa na entrega; o principal sobe para o lugar comum depois.

## Dados: o que as telas recebem

As telas não leem a resposta crua do back. Leem **modelos de tela** (`src/api/modelos.ts`), montados por adaptadores (`src/api/adaptadores/`) a partir do contrato (`contrato/esquemas.ts`). Quando o Kristen aplicar as correções e os nomes dos campos dele forem outros, mudam o contrato, o servidor falso e os adaptadores; as telas não mudam.

- As telas são desenhadas para o back corrigido (lista em `maquetes/revisao/rodada-2.md`). No contrato, tudo o que o back de hoje ainda não manda é opcional e marcado `LACUNA`. O servidor falso manda tudo. O adaptador preenche o que falta com o comportamento de hoje (por exemplo: sem "quem sou eu", ninguém é "você"), para o front também funcionar no back atual.
- As consultas ficam em `src/api/consultas.ts` (TanStack Query): um gancho por leitura (`useEu`, `useCriancas`, `useLinhaDoTempo`, `useDocumento`, `useLeituras`, `useExames`, `useSerie`, `useSobre`, `useVisaoDaEscola`, `useAvisos`, `useObservacoes`, `usePessoas`) e um por escrita (`usePedirLink`, `useEntrarPeloLink`, `useConfirmarCodigo`, `useSair`, `useCriarHistorico`, `useEnviarDocumento`, `useDecidir`, `useConfirmarLaudo`, `useDescartarLaudo`, `useConferirTambem`, `useRegistrarManual`, `useGravarSobre`, `useMarcarCiente`, `useEscreverObservacao`, `usePedirCodigoDoDia`, `useBaixar`). Cada escrita invalida as leituras que mudam.
- Toda leitura permitida vira um evento no registro que a família vê. Nenhuma tela faz uma chamada por item de lista. Documento em andamento é consultado só enquanto está em andamento e com a aba visível (`src/dominio/envio/acompanhar.ts`). A imagem de cada página é buscada uma vez.
- Erro: `ErroDaApi` com `tipo` e `codigo`. A tela mostra o texto de `src/textos/erros.ts`, nunca o código cru. 401 leva a `/entrar`; 404 mostra "não encontramos" sem dizer se o recurso existe.

## Rotas (em `src/rotas.tsx`, o único lugar)

| Caminho | Arquivo da tela | Quem vê |
|---|---|---|
| `/entrar` | `telas/entrar/Entrar.tsx` (pedir o link, "link enviado") | todos |
| `/entrar/link` | `telas/entrar/AbrirLink.tsx` (o clique que entra; o código só em navegador novo) | todos |
| `/criancas` | `telas/criancas/Criancas.tsx` (lista no fio; quem tem uma criança só vai direto para ela; quem não tem nenhuma vê o começo) | conta aberta |
| `/criar` | `telas/criancas/Criar.tsx` | responsável |
| `/aguardando/:childId` | `telas/criancas/Aguardando.tsx` (vínculo pendente, aprovado, recusado) | responsável |
| `/c/:childId` | `telas/linha-do-tempo/LinhaDoTempo.tsx` (a casa da criança; a lista leva a escola para `/c/:childId/escola`, e a escola que digita este endereço, o de Exames ou o de um laudo lê "não encontramos") | família e saúde |
| `/c/:childId/registro/:documentId` | `telas/linha-do-tempo/Registro.tsx` | família e saúde |
| `/c/:childId/sobre` | `telas/linha-do-tempo/EditarSobre.tsx` | responsável |
| `/c/:childId/enviar` | `telas/enviar/Enviar.tsx` (escolher, ver antes de enviar, enviando) | quem pode enviar |
| `/c/:childId/laudo/:documentId` | `telas/enviar/Laudo.tsx` (leitura, conferência, confirmado, registro à mão, recusa: a mesma tela continua depois do envio) | quem enviou; a médica em laudo da família |
| `/c/:childId/exames` | `telas/exames/Exames.tsx` | família e saúde nível tudo |
| `/c/:childId/exames/:exameId` | `telas/exames/Grafico.tsx` | família e saúde nível tudo |
| `/c/:childId/escola` | `telas/escola/Escola.tsx` | escola |
| `/c/:childId/escola/observacao` | `telas/escola/Observacao.tsx` | escola |
| `/sair` | `telas/entrar/Sair.tsx` | conta aberta |
| `*` | `moldura/NaoEncontrado.tsx` | todos |

Cada arquivo de tela exporta o componente com o mesmo nome do arquivo, como exportação padrão. Os rascunhos do começo já foram todos trocados pelas telas.

## Moldura (`src/moldura/`)

- `Sessao`: provê quem está usando (`useEu`), as crianças e o perfil na criança da rota (`responsavel`, `profissional` com nível, `escola`). `Guarda` leva para `/entrar` quem não entrou e para a tela certa quem não pode ver a rota.
- `CasaDaCrianca`: a moldura das rotas `/c/:childId/...`: topo (grande na linha do tempo e na escola, com o estado rolado; curto de seção em Exames; curto de tarefa em enviar, laudo, registro, sobre, observação), navegação (só com mais de uma seção), conta, doca do telefone.
- O que mais de um fluxo usa e precisa dos dados fica na moldura: a falha de busca dentro da casa (`FalhaNaBusca`) e baixar com o código do dia (`Baixar.tsx`). O que não precisa dos dados fica em `src/ui` (o céu inteiro, as linhas do cartão "Sobre a criança").
- O aplicativo é uma página só para computador e telefone: o arranjo muda em 720 px. Sem biblioteca de componentes.

## Peças (`src/ui/`)

Cada peça é um componente com o seu CSS Module, usando só os tokens de `src/estilo/`. A lista mínima, com os nomes que as telas vão importar de `src/ui`:

`Botao`, `LinkBotao`, `Campo`, `CampoDeTexto`, `Selo`, `Folha`, `Papel`, `Ficticio`, `Aviso`, `Fio`, `FioItem`, `FioEntrada`, `Pipa`, `PalavraDaMarca`, `Ceu`, `Constelacao`, `Topo`, `Nav`, `Conta`, `Doca`, `Voltar`, `Visor`, `Dialogo`.

- `Fio` e `FioItem` são o fio em fluxo de `maquetes/fio.css` (estados `aceso`, `futuro`, `sem-ponto`, `fiando`, `fim`), com o desenho da ponta descendo de uma vez (o que `maquetes/fio.js` faz) e tudo parado com "menos movimento".
- `Visor` é o papel do laudo (no computador abre com a página inteira na largura do visor, do alto; no telefone, em tamanho de leitura): arrastar, rolar, pinça, "Mais perto", "Mais longe", "Página inteira" ou "Tela cheia", troca de página, posição lembrada entre itens. Os controles ficam embaixo do papel. Nada é marcado no papel.
- `Selo` leva o ponto do fio: vazado em "Aguardando confirmação", cheio em "Conferido".
- O agente "peças" documenta cada peça em `src/ui/LEIA.md` (o que é, propriedades, exemplo) e monta a rota de desenvolvimento `/pecas`, que mostra todas, para comparar com `maquetes/00-sistema.html`.
- **A linguagem de interação mora nas peças** (desde 29/11/2026): como a coisa responde ao mouse, ao foco, ao dedo e enquanto anda está escrita em `src/ui/LEIA.md` ("A linguagem de interação") e vem pronta na `Folha` com `abre`, na classe `linhaQueAbre` de `estilo/comum.module.css`, no link `link`, no `Botao` andando e no ponto do fio. A tela marca o link que abre com `data-abre` e herda o resto; não reinventa o passar do mouse.

## Arranjo, altura e rolagem (revisão de 29/11/2026)

Três revisões de layout (monitor grande, notebook e telefone) deram nestas regras. Elas valem em toda tela, em 1920 x 900, 1536 x 730 (o monitor mais provável do Arthur), 1440 x 900, 1366 x 650, 390 x 844 e 360 x 640; `e2e/arranjo.spec.ts` confere cada uma pelo DOM. O detalhe de cada peça está em `src/ui/LEIA.md` ("A moldura").

- **Quadro de 1440 px, centrado.** O céu e o campo vão de ponta a ponta; o conteúdo do topo, o corpo e o conteúdo das telas de céu inteiro ficam num quadro de até 1440 px (`--quadro`). Numa janela mais larga crescem só as margens de fora, iguais dos dois lados. Dentro do quadro nada cresce além do que as maquetes definem. Cada tela tem uma borda direita só: o corpo termina a 40 px da borda do quadro, a mesma do texto da conta no topo.
- **A navegação no mesmo lugar em todo topo.** As abas e a conta ficam à direita, numa linha de 40 px com o meio em y = 31 (no telefone, a conta com o meio em y = 26), no topo grande, no encolhido, no de seção e no de tarefa; na linha de cima do topo grande, a palavra da marca à esquerda. Trocar de seção não mexe nas abas. O topo curto continua sem a palavra da marca.
- **Topo grande de 152 px na janela baixa** (computador com menos de 704 px de altura), com a pipa no eixo da palavra e o fio.
- **A página só rola quando o conteúdo passa da janela**, e acaba logo depois do último conteúdo (no computador, o respiro de 32 px é medido e some quando o conteúdo cabe; no telefone, 16 px mais a doca).
- **Uma barra de rolagem por tela.** A coluna ao lado da linha do tempo acompanha a página (presa ao rolar, com o alto medido), sem caixa de rolagem própria. O laudo, a conferência e o registro aberto ocupam a altura exata da janela no computador: o papel e a coluna rolam cada um por dentro, e a ação do fim fica presa no pé da coluna, com um fio de 1 px separando do que rola.
- **Telas de tarefa** (entrar e os passos dela, criar, enviar, observação, registro à mão, escrever o cartão): o campo e o botão principal aparecem inteiros sem rolar, em todos os tamanhos; a entrada não rola nada em 1366 x 650 nem em 1280 x 620.
- **Telefone:** nada atrás da doca, em nenhum estado, nem com a página rolada até o fim; com o teclado aberto, o campo da vez e o botão principal continuam à vista. A sobra de altura vai para o papel do laudo e para o campo de texto, nunca para vazio.
- **Nenhuma rolagem de lado.** O que tem altura fixa (o gráfico, o alto do céu, o campo de texto) encolhe com a altura da janela.

## Regras que valem em todo o código

- Português do Brasil em nomes de arquivo, de componente e em texto de tela. Sem travessão (U+2012 a U+2015) em lugar nenhum, nem em comentário. `npm run conferir-texto` confere.
- Só dado fictício. Nenhum segredo. Nada de dado clínico, token ou código em `localStorage` (só o identificador do aparelho, que já existe).
- Nunca interpretar valor de exame: nada de alto, baixo, alterado, normal, cor por valor, faixa desenhada (`npm run conferir-regras` confere as palavras em `src/textos`, nos `textos.ts` e no JSX). Escola nunca vê exame, laudo nem gráfico, nem texto que insinue que existem. Nada marcado no papel do laudo.
- Um botão principal por tela; um ponto aceso por tela; títulos sem pular nível; alvo de toque de 44 px no telefone; texto com 13 px ou mais; contraste de 4,5 para 1; foco visível; tudo usável só com o teclado.
- Sem sombra, degradê, emoji, ícone decorativo ou pílula. Cor e cantos só pelos tokens. `npm run conferir-regras` confere sombra, degradê, emoji e cor escrita à mão; exceção só com motivo, no próprio script.
- Toda tela leva "Só dado fictício".
- Comentário diz o porquê, não o quê. Sem código morto. TypeScript estrito, sem `any`.
- Não fazer commit. Não usar a ferramenta Artifact.

## Como cada parte prova que funciona

- Teste de unidade (Vitest) para regra que tenha conta ou decisão.
- Um roteiro de ponta a ponta por fluxo (`e2e/<fluxo>.spec.ts`), contra o servidor falso, no computador (1440 x 900) e no telefone (390 x 844), percorrendo o caminho principal e pelo menos um erro.
- O arranjo de todas as telas principais nos seis tamanhos da revisão: `e2e/arranjo.spec.ts`.
- As capturas de todas as telas e estados nos seis tamanhos: `node scripts/capturar-telas.mjs <pasta>` (com o servidor falso e o Vite de pé). Rode um roteiro por vez, com um navegador só.
- Captura das telas principais ao lado dos quadros da maquete, olhadas uma a uma.
- `npm run tipos` sem erro nos arquivos da própria pasta.
- `npm run conferir-regras` sem achado novo: o que for de outra pasta vira exceção marcada "a corrigir", com o motivo.
