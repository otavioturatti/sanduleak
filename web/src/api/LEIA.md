# Dados do front: modelos, consultas e servidor falso

As telas leem **modelos de tela** (`modelos.ts`) pelos **ganchos** de `consultas.ts`. Nenhuma tela chama `fetch`, o cliente ou a porta direto. O caminho de cada dado:

```
back (ou duplo/) -> http.ts (porta: valida pelo contrato) -> cliente.ts (uma função por coisa) -> adaptadores/ (contrato -> modelo) -> consultas.ts (TanStack Query) -> tela
```

As telas são desenhadas para o **back corrigido** (pedidos de 28/11/2026, `maquetes/revisao/rodada-2.md`). No contrato (`contrato/esquemas.ts` e `rotas.ts`) tudo o que o back não manda é opcional e marcado `LACUNA`. O servidor falso manda tudo. Os adaptadores preenchem o que falta com um caminho de reserva: o front funciona em qualquer back, mostrando menos onde falta campo.

## Os backs vivos (29/11/2026)

Registro de 29/11/2026, de antes da junção dos dois backs. Os ramos e commits citados nesta página (`origin/kristina`, `origin/arthur-correcoes-back`, `d4f1cdb`, `608967d` e os demais) são do repositório privado do time e não existem neste. O back deste repositório está em `backend/`. Os nomes dos modos ficaram como estavam.

Há dois backs rodando, e um terceiro vem quando o Kristen juntar os dois:

- **o da dev**: `origin/kristina` em d4f1cdb (o `backend/` da `dev` em 76ea066). É o de referência: `contrato/fonte.json` está travado nele e `npm run conferir-fonte` lê `origin/kristina`.
- **o da demonstração**: `origin/arthur-correcoes-back` (608967d mais 14 correções). Não tem nada de d4f1cdb; tem a unidade do catálogo no item barrado (R4-1) e as leituras para quem confirma sem ver as curvas (R2-2).

Por isso nada que só um deles manda é obrigatório no esquema; o que nasceu em d4f1cdb leva a marca "desde d4f1cdb" no esquema e `soNaDev` em `rotas.ts`. O servidor falso imita cada um (`duplo/LEIA.md`, modos dev e demonstração). O que o front faz quando o back não tem:

| Rota ou campo | Back da dev | Back da demonstração | Sem ele, o front |
|---|---|---|---|
| `GET /me` | tem | 404 do roteamento | confere a sessão pela lista de crianças; ninguém é "você" |
| `POST /documents/{id}/discard` | tem (a família descarta qualquer um) | 404 | `podeDescartar` falso: a tela não oferece |
| `GET /children/{id}/exams/series` | tem | 404 | `useSeries` devolve nulo; o gráfico pede a série de cada exame |
| `unidadeCorrigida` na decisão | exigida (400 sem ela) | ignorada | o cliente manda sempre que sabe a unidade |
| `unidadePadrao` no item barrado | nula (R4-1 aberto) | a do catálogo | busca a unidade na série do exame (uma leitura por exame que falta, guardada) |
| origem, `podeConferir`, `podeAbrir`, `podeBaixar`, `podeDescartar`, `enviadoPorVoce` no documento | tem, sem olhar o estado | não tem | pela matriz e por tentativa; com o campo, cruzado com o estado. O documento enviado por esta aba (`src/api/enviadosNestaAba.ts`) é "enviado por você" |
| `podeAbrir` (documento, registro, ponto) | documento: tem (diz "não" ao nível tudo no laudo da família, corrigido); registro e ponto: LACUNA | não tem | "não" só quando o back diz, quando a matriz proíbe o perfil (escola) ou quando ela dá "só os próprios" a um laudo sabidamente de outra pessoa; o resto, por tentativa: a tela pede a página e o 404 vira "sem papel" |
| origem, laboratório, coleta, `podeConferir`, `recusa` no registro | tem | não tem | título genérico, conferir por tentativa; a coleta do registro nunca vira data do documento |
| recusado na linha do tempo | para quem enviou, para sempre | não aparece | a situação `recusado` só existe se vier |
| `coletas`, `casasDecimais`, `pontos` em `/exams` | tem | não tem | a lista busca a série de cada exame (`useExamesComPontos`): uma leitura por exame, cada uma com a sua linha no registro de acessos. Se alguma série não vem, fica a tabela com o último valor e o gráfico a um clique |
| `enviadoPor` no ponto da série | tem | não tem | ninguém é "você" no ponto |
| `dataNascimento` na lista | tem | não tem | sem nascimento |
| `dispositivoCompartilhado` na entrada | sessão de 4 horas | ignorado (30 dias) | o contrato e o servidor falso aceitam; nenhum gancho manda ainda (o controle na tela de entrar espera maquete) |
| `childId` no documento | não tem | não tem | a guarda "laudo de uma criança no endereço de outra" (I8) não dispara: só funciona quando o back mandar a criança do documento. É pedido ao back |
| `conferencias`, `podeConferirTambem`, `childId`, `podeMudarDepoisDaFamilia`, `statusDoDocumento`, `itensAConferir`, `miniatura`, `dataDoDocumento`, pessoas, `/confirm`, `laudosAConferir`, `cienteEm` | LACUNA | LACUNA | quem conferiu fica nulo (nada afirmado), sem "Conferir também", sem mudar depois da família, página a página, e assim por diante |

## Como ligar

`src/main.tsx` envolve o aplicativo com `ProvedorDosDados`:

```tsx
<ProvedorDosDados opcoes={{ aoPerderASessao: () => navegar('/entrar') }}>...</ProvedorDosDados>
```

`aoPerderASessao` é chamado em qualquer 401. Os testes passam `cliente` (com um `fetch` falso) e `consultas` próprios (ver `consultas.test.ts`).

## Modelos (`modelos.ts`)

| Modelo | O que é |
|---|---|
| `Eu` | Quem usa: `id`, `nome`, `tipoDeConta`, `verificado`. No back sem `GET /me` (o da demonstração) `id` e `tipoDeConta` vêm nulos e ninguém é "você". |
| `CriancaDaLista` | Uma criança da lista: perfil, nível, vínculo, `nascimento`, `laudosAConferir` (nulo quando o back não diz), `meuGrupo` (a estrela de quem usa) e `pode` (o que a matriz deixa). |
| `OQuePosso` | O que quem usa pode fazer na criança, pela matriz (`contrato/matriz.ts`): ver exames, enviar, editar o cartão, escola, observação, avisos, baixar. |
| `Pessoa`, `PessoasDaCrianca` | A constelação: pessoas (nome só para família e nível tudo), e o estado de cada estrela (`acesa`, `presente`, `apagada`). |
| `QuemEnviou`, `QuemConferiu` | Quem enviou ou conferiu, já com `ehVoce`, nome (pela lista de pessoas), selo e grupo. |
| `Registro` | Item da linha do tempo: `titulo` montado (o laboratório como no título do laudo: "Laudo de exames, Laboratório Quelvara", sem "de Análises Clínicas"), `situacao` (`lendo`, `aguardando`, `conferido`, `sem_leitura`, `manual`, `nao_confirmado`, `recusado`), `dataDoDocumento`, `enviadoEm`, `dataNoFio`, `selos`, `valoresAConferir`, `podeConferir` (só aguardando), `podeConferirTambem`, `esperaPorVoce` (só com a leitura terminada), `podeEsperarPorVoce` (o laudo aguardando de quem usa, sem se saber se a leitura terminou: o caso dos dois backs vivos), `podeAbrir`, `podeBaixar`, `miniatura` (endereço `data:`), `recusa`, `conferidoPor`, `semConferenciaDoMedico` (`boolean \| null`: nulo quando o back não disse quem conferiu; a tela não afirma nada). |
| `LinhaDoTempo` | Os registros já pedidos, `esperamPorVoce` (a linha do alto), `temMais`, `ordenadaPeloDocumento` (falso quando o back não manda a data do documento). |
| `Documento`, `Pagina` | O andamento da leitura (`status`, `emAndamento`, `paginas`, `paginasLidas`), o cabeçalho lido, o que quem usa pode fazer (`podeConferir`, `podeConferirTambem`, `podeDescartar`, `podeMudarDepoisDaFamilia`), `childId` (nulo quando o back não diz), `semConferenciaDoMedico` (`boolean \| null`) e `doContrato`, para a máquina do envio. |
| `Conferencia` | A tela de conferir: `paginas` (cada uma com `emDuvida` e `semDuvida`), `emDuvida` do laudo inteiro, `faltamDecidir`, `daVez`, `dataDaColeta` (lida, situação, motivos, `precisaInformar`), `nomeConfere`, `leituraTerminada` e as contas do laudo. |
| `ItemDaConferencia` | Um valor lido: nome, impresso, valor lido, motivos, `decisoesPossiveis`, decisão, `valorQueEntra`, `unidadeGuardada` (a do item, ou a do catálogo; é a que vai em `unidadeCorrigida`), `unidadeDoCampo`, `fatorDoPapel`, `casasDecimais`. |
| `PendenciaDoLaudo` | O que falta para confirmar: leitura em andamento, decisões, data da coleta. |
| `ExameDaLista`, `PontoPequeno` | Exame da lista, em ordem alfabética, com os `pontos` do gráfico pequeno (nulos no back da demonstração). |
| `Serie`, `PontoDaSerie` | A curva aberta: cada ponto com laboratório, referência impressa, quem enviou, conferências, `podeVerLaudo` e `podeBaixar`; `referencias` distintas como texto. |
| `SobreACrianca`, `LinhaDoSobre` | O cartão: o texto livre e as linhas "Título: texto" já separadas (`ehCrise` marca a linha da crise). |
| `VisaoDaEscola` | A tela da escola numa leitura só: cartão, avisos (com `cienteEm`) e observações. |
| `Aviso` | Um alerta: origem, autor (nulo na rota da escola), `lido`, `cienteEm`, `podeMarcarCiente`. |
| `Observacao` | Uma observação da escola, com `daMinhaConta` e o nome da conta quando se sabe. |
| `EntradaPeloLink`, `OQueBaixar`, `ArquivoBaixado` | Resultados e pedidos das escritas de entrar e baixar. |

Funções de apoio, puras, importadas de `consultas.ts`: `valorParaGuardar(item, digitado)` (a conta da unidade, para "Será guardado como 323.000 /mm³") e `faltaParaConfirmarOLaudo(conferencia, dataInformada, hojeUtc)`. `salvarNoAparelho(baixado)` entrega ao navegador o arquivo de `useBaixar`.

## Ganchos (`consultas.ts`)

Leituras (cada uma devolve o resultado do TanStack Query com o modelo em `data` e `ErroDaApi` em `error`):

| Gancho | O que lê |
|---|---|
| `useEu()` | Quem usa. Sem sessão: erro `sem_sessao`. Sem `GET /me` (back da demonstração), confere a sessão pela lista de crianças. |
| `useCriancas()` | As crianças, quem tem laudo esperando primeiro, o resto em ordem alfabética (todas as páginas). |
| `usePessoas(childId)` | A constelação. |
| `useLinhaDoTempo(childId, { enabled }?)` | A linha do tempo, com `carregarMais()` e `carregandoMais`. `enabled` falso não lê. |
| `useDocumento(documentId, childId?)` | O documento; consulta de novo sozinho só em leitura e com a aba visível, e para no 404 (documento descartado em outra aba). `espera`: `consultando`, `aba_oculta`, `espera_esgotada` (6 minutos sem novidade com a aba à vista), `terminou`; na volta da aba, consulta antes de concluir; `esperarMais()` volta a acompanhar. |
| `useLeituras(documentId, childId?)` | A `Conferencia` do laudo. Busca de novo quando uma página fica pronta. Com `childId`, cada item diz quem guardou a decisão (`decididaPor`) e o item que veio sem unidade ganha a do catálogo. |
| `useImagemDaPagina(documentId, numero, ligado?)` | A imagem da página para o visor (endereço `blob:`), buscada uma vez. |
| `useExames(childId)` | A lista de exames, como o back manda (com ou sem os pontos). |
| `useExamesComPontos(childId)` | A lista com os pontos do gráfico pequeno em qualquer back: no que não manda os pontos, pede a série de cada exame e guarda na memória que `useSerie` usa. `buscando` e `faltou` dizem o andamento. |
| `useSerie(childId, exameId)` | A curva de um exame. Ponto sem valor fica fora. |
| `useSeries(childId, exameIds?)` | Várias curvas numa leitura (back da dev); nulo no back sem a rota. |
| `useSobre(childId)` | O cartão "Sobre a criança". |
| `useVisaoDaEscola(childId, { enabled }?)` | A tela da escola. `enabled` falso não lê (a moldura espera a guarda). |
| `useAvisos(childId)` | Os avisos (família e saúde). |
| `useObservacoes(childId)` | As observações da escola, pela rota da escola (a família lê ali). |

Escritas (`useMutation`; cada uma invalida só as leituras que muda):

| Gancho | Pedido | O que faz |
|---|---|---|
| `usePedirLink()` | `{ email, celular }` | Pede o link de entrada. |
| `useEntrarPeloLink()` | `{ token }` | O clique em "Entrar"; devolve `{ entrou }` ou `{ entrou: false, canal }` (aparelho novo). Ao entrar, roda as limpezas de `aoSair` e apaga a memória das consultas (a única limpeza da entrada). |
| `useConfirmarCodigo()` | `{ token, codigo }` | O código do SMS em navegador novo. Ao entrar, a mesma limpeza. |
| `useSair()` | | Só o pedido ao back. Apagar a aba (consultas e `aoSair`) é de `encerrarNaAba` (`src/moldura/fimDaSessao.ts`). |
| `useCriarHistorico()` | `CriarHistorico` | Cria o histórico; devolve `{ childId }`. |
| `useEnviarDocumento()` | `{ childId, arquivo, sinal? }` | Envia o PDF cru; devolve `{ documentId }`. |
| `useDecidir()` | `{ documentId, itemId, decisao, valorCorrigido?, unidadeCorrigida? }` | Guarda a decisão na hora (a tela já mostra antes da resposta; com sucesso, não relê as leituras). Se falhar, volta só o item que falhou ao valor de antes e marca as leituras como velhas, lidas de novo. Em "corrigido" manda `unidadeCorrigida` (a `unidadeGuardada` do item; sem o campo, a da conferência em memória). |
| `useConfirmarLaudo()` | `{ childId, documentId, dataColeta? }` | Uma confirmação para o laudo inteiro. Nos dois backs vivos a rota não existe: confirma página a página no mesmo clique. |
| `useDescartarLaudo()` | `{ childId, documentId }` | Tira o laudo ainda não confirmado (back da dev; no da demonstração `podeDescartar` vem falso). Some da memória com as imagens. |
| `useConferirTambem()` | `{ childId, documentId }` | O médico nível tudo confere também o laudo da família. |
| `useRegistrarManual()` | `{ childId, documentId, data, tipo }` | Registro à mão de documento sem leitura. |
| `useGravarSobre()` | `{ childId, conteudo }` | Versão nova do cartão. |
| `useMarcarCiente()` | `{ childId, alertId }` | Ciente de um aviso. |
| `useEscreverObservacao()` | `{ childId, tema, texto }` | Observação da escola. |
| `usePedirCodigoDoDia()` | | Manda o SMS do código do dia. |
| `useBaixar()` | `{ oQue, codigo? }` | Baixa a cópia limpa ou a linha do tempo; com `codigo`, confirma o código do dia antes. `salvarNoAparelho(arquivo)` entrega ao navegador. As telas não chamam direto: a conversa inteira (pedir o SMS uma vez, contar os erros) é `useBaixarComCodigo` de `src/moldura/Baixar.tsx`. |

Regras: nada repete sozinho (sem nova tentativa, sem consulta ao voltar o foco); uma resposta vale por 5 minutos; as chaves (`chaves`) têm uma raiz por recurso, para invalidar o documento não buscar de novo a imagem da página. Cada leitura permitida vira um evento no registro de acessos que a família vê.

## Como entrar com cada conta fictícia

Com `npm run duplo` e `npm run dev` rodando (portas em `web/LEIA.md`):

- **Atalho:** abra `http://localhost:5173/__duplo/entrar?pessoa=<chave>` (com `&destino=/c/...` para ir a outra tela). O servidor falso abre a sessão e redireciona.
- **Pelo link, como no back:** em `/entrar`, use o e-mail e o celular da tabela. O link chega na caixa de saída do servidor falso: `http://localhost:5173/__duplo/caixa` (ou a pasta `duplo/.caixa-de-saida/`). Num navegador novo o código de 6 dígitos chega na mesma caixa.
- **Voltar ao estado inicial:** `POST http://127.0.0.1:8180/__duplo/reiniciar` (corpo `{}`; `{ "lacunas": false }` imita o back da dev; com `"back": "demonstracao"`, o da demonstração). O estado fica na memória do servidor falso e sobrevive a recarregar a página.

| Chave | Quem | E-mail | Celular |
|---|---|---|---|
| `medica` | Dra. Iolanda Ferraz Quintal, nível tudo, verificada (CRM), 8 crianças, Benício e Leocádia com laudo esperando | medica@exemplo.test | +5500000000002 |
| `familia` | A mãe, responsável pelo Benício (sem nome na conta) | familia@exemplo.test | +5500000000001 |
| `profissional` | Taíssa Moreira Valente, nível essencial, não verificada | profissional@exemplo.test | +5500000000003 |
| `escola` | Escola Girassol de Exemplo | escola@exemplo.test | +5500000000004 |
| `nova` | Conta de família sem nenhuma criança | nova@exemplo.test | +5500000000007 |
| `visitante`, `revogado` | Link de visita (nível tudo) e profissional que perdeu o acesso | ver `duplo/LEIA.md` | |

## Cenários do servidor falso

Um laudo pronto para a tela abrir direto: `POST /__duplo/laudo { "cenario": "cena", "pessoa": "familia", "ate": "lido" }` devolve `{ documentId, childId, status }`; a tela é `/c/<childId>/laudo/<documentId>`. Ou envie um PDF pela tela depois de `POST /__duplo/proximo-envio { "cenario": ... }`. Nos roteiros, `criarLaudo` e `entrarComo` de `e2e/apoio/`.

| # | Cenário | O que acontece |
|---|---|---|
| 1 | `cena` | A cena do vídeo: laudo Quelvara de 2 páginas; na página 1 (17 valores, 15 sem dúvida) a hemoglobina glicada lida 51 % com referência "4,0 a 5,6 %" e o GAMA GT com nome não reconhecido; página 2 com 6 sem dúvida. Confirmado com 5,1: 22 em Exames e 1 guardado sem gráfico. É o padrão de quem envia o laudo 01. |
| 2 | `pagina-inteira` | Página inteira em dúvida, 17 itens. |
| 3 | `tudo-certo` | Laudo da Lumeral sem dúvida: entra conferido sem toque (nos backs vivos espera "Confirmar"). |
| 4 | `sem-leitura` | Sem leitura automática: registro à mão. |
| 5 | `recusado` | O leitor recusa (`nao_abriu`, ou o código pedido); quem enviou vê na linha do tempo, com o motivo. |
| 6 | `nome-diferente` | O nome impresso não confere (`nomeConfere` falso). |
| 7 | `sem-data` | Sem data da coleta: a data vai com "Confirmar laudo". |
| 8 | `unidade` | Plaquetas impressas 323 x10³/µL lidas 353: a pessoa digita 323 e fica 323.000 /mm³. |
| 9 | (estado base) | Laudo da família de 17/10/2023 já conferido por ela, à espera da médica ("Conferir também"). `POST /__duplo/laudo { "cenario": "cena", "pessoa": "familia", "ate": "conferido" }` cria outro, de hoje. |

Os outros cenários (`barrado`, `duas-paginas`, `preso`, `motor-fora`, `motor-ocupado`, `motor-falhou`, `nao-reconhecido`, `sem-unidade`) e o estado base estão em `duplo/LEIA.md`.

## Sair e 401

O 401 e as saídas são da moldura (`src/moldura/fimDaSessao.ts`, `encerrarNaAba`): ela apaga a memória das consultas e roda as limpezas de `aoSair` (`src/api/aoSair.ts`), uma vez. A camada de dados não apaga nada sozinha no 401 (avisaria em dobro e a tela montada pediria tudo de novo). Ao sair do cache, a imagem de cada página (`blob:`) é liberada. A entrada é da camada de dados: `useEntrarPeloLink` e `useConfirmarCodigo` rodam as limpezas de `aoSair` e apagam a memória das consultas; a tela de entrar só avisa as outras abas.

## O laudo de uma criança no endereço de outra (I8)

A guarda (`ehDaCrianca` em `src/telas/enviar/regra.ts`) só funciona quando o back manda `childId` no documento. Nenhum back vivo manda (`ConsultarDocumento.cs:15-17` nos dois): contra eles o laudo da Leocádia abre em `/c/<Benício>/laudo/...` com o nome do Benício no alto. É pedido ao back (LACUNA, proposta nossa); o servidor falso com as lacunas já manda.

## O que muda quando o back corrigido chegar

1. Rodar `npm run conferir-fonte` contra a branch nova (`SANDULEAK_BACK=origin/<branch>`). Rota marcada `lacuna` que já existe vira aviso: tirar a marca em `contrato/rotas.ts`.
2. Para cada campo `LACUNA` de `contrato/esquemas.ts`: se o Kristen usou outro nome, trocar no esquema, no servidor falso e no adaptador. As telas não mudam. Os nomes marcados "proposta nossa" são os que mais devem mudar: `laudosAConferir`, `enviadoPorVoce`, `podeConferirTambem`, `podeDescartar`, `conferencias`, `dataDoDocumento`, `recusa` e `miniatura` no registro, o status `recusado` na linha do tempo, `fatorDoPapel`, `casasDecimais` e `decididaPor` na leitura, `pontos` no exame, `origem`, `enviadoPor`, `podeAbrir`, `podeBaixar` e `conferencias` no ponto da série, `cienteEm` na rota da escola, e as rotas `POST /documents/{id}/confirm` e `POST /documents/{id}/discard`. Vêm do back ou da branch de correções: `dataNascimento` (nome do formulário de criar histórico), a `unidadePadrao` no item em dúvida (R4-1) e a rota de validação usada em "Conferir também" (`POST /documents/{id}/validate`, que já existe).
3. Quando um campo deixar de ser opcional no back, ele pode deixar de ser opcional no esquema, e o caminho de reserva sai do adaptador (e o caminho página a página sai de `useConfirmarLaudo`).
4. Gravar respostas reais com `contrato/conferir-respostas.mjs` e conferir a forma.
