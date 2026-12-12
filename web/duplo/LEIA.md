# Duplo do back

Servidor falso do back do Sanduleak, para o front ser desenvolvido e testado sem o back real. Ele imita a borda HTTP do back: as rotas de `contrato/rotas.ts`, com os mesmos status, corpos, cabeçalhos, códigos de erro e a mesma ordem de checagem. Trocar o duplo pelo back real é só mudar o alvo do proxy do Vite (`SANDULEAK_API`).

Registro de 29/11/2026: os ramos e commits citados nesta página (`origin/kristina`, `origin/arthur-correcoes-back`, `d4f1cdb`, `608967d` e os demais) são do repositório privado do time e não existem neste. O back deste repositório está em `backend/`. Os nomes dos modos continuam os mesmos.

Há três backs para imitar (29/11/2026), e o duplo tem um modo para cada:

| Modo | Como ligar | O que é |
|---|---|---|
| corrigido | padrão (`DUPLO_LACUNAS` ligado) | O back que as telas esperam: tudo o que o contrato marca LACUNA, mais o que o back da dev já tem |
| dev | `DUPLO_LACUNAS=0` (ou `{ "lacunas": false }` no reiniciar) | Exatamente o back da dev, `origin/kristina` em d4f1cdb (o `backend/` da `dev` em 76ea066): `GET /me`, descartar, `GET /children/{id}/exams/series`, os campos novos (origem, `podeConferir` e as bandeiras sem olhar o estado, pontos em `/exams`, `enviadoPor`, nascimento, laboratório e coleta na linha do tempo), o recusado na linha de quem enviou, a unidade obrigatória na correção e a sessão de 4 horas em computador compartilhado. Nenhum campo LACUNA |
| demonstração | `DUPLO_LACUNAS=0 DUPLO_BACK=demonstracao` (ou `{ "lacunas": false, "back": "demonstracao" }`) | O back que roda na demonstração do time, `origin/arthur-correcoes-back` (608967d mais 14 correções): nada de d4f1cdb (as três rotas dão 404 do roteamento, nenhum campo novo, o recusado não aparece, a unidade da correção é ignorada, a página do laudo da família não abre para a médica), com a unidade do catálogo no item barrado (R4-1, 019d631) e as leituras do que o essencial e o revogado podem confirmar (R2-2, 6ca5f58, ação LeiturasDoDocumento) |

Os testes conferem a forma de cada resposta nos três modos (`rotas.test.ts`) e o que muda de um para outro (`backs.test.ts`). A recusa do motor depois de aberto (2d8eacd) não tem cenário no duplo.

Tudo aqui é fictício: pessoas, criança, laboratórios, médicos, endereços e valores. Os laudos do acervo dizem "Documento fictício, gerado para teste de software". O duplo nunca interpreta valor de exame: a referência sai como o texto impresso.

## Como subir

```
cd web
npm run duplo     # em um terminal: http://127.0.0.1:8180
npm run dev       # em outro: http://localhost:5173, com /api repassado ao duplo
```

Para entrar, use um e-mail e um celular da tabela de pessoas. O link chega na caixa de saída: em arquivo, em `duplo/.caixa-de-saida/`, no mesmo formato do back (`canal`, `para`, linha em branco, texto), ou em `GET http://127.0.0.1:8180/__duplo/caixa` (também pelo Vite, em `http://localhost:5173/__duplo/caixa`). Com o aparelho confiável da pessoa (o `deviceId` da tabela), o link abre a sessão direto; com qualquer outro aparelho, chega um código de 6 dígitos por "SMS" na mesma caixa.

Atalho de desenvolvimento: `http://localhost:5173/__duplo/entrar?pessoa=medica` abre a sessão da pessoa e leva a `/criancas` (ou a `&destino=/c/...`). O Vite repassa `/__duplo` ao servidor falso só quando `SANDULEAK_API` não está definida.

## Variáveis

| Variável | Padrão | O que faz |
|---|---|---|
| `PORTA_DUPLO` | `8180` | Porta, sempre em `127.0.0.1`. A mesma variável que o Vite (alvo do proxy) e o Playwright leem. `DUPLO_PORTA`, se vier, vale mais |
| `PORTA_FRONT` | `5173` | Porta do front: a origem aceita é `http://localhost:<PORTA_FRONT>`. `DUPLO_ORIGEM`, se vier, vale mais |
| `DUPLO_ORIGEM` | `http://localhost:5173` | Origem aceita em POST, PUT, PATCH e DELETE (403 `origem_invalida` fora dela) e base dos links (`/entrar#t=...`) |
| `DUPLO_CAIXA` | `duplo/.caixa-de-saida` | Pasta dos avisos. O duplo esvazia os arquivos dele ao subir e ao reiniciar. Fora da porta 8180, o padrão é a subpasta `porta-<porta>`, para dois servidores falsos não apagarem os avisos um do outro |
| `DUPLO_VELOCIDADE` | `1` | Multiplica o relógio da leitura (10 deixa a leitura 10 vezes mais rápida) |
| `DUPLO_LIMITE_LOGIN` | `300` | Pedidos de login por minuto por endereço, somados entre as rotas `limitada`. O back usa 5 |
| `DUPLO_LACUNAS` | ligado | `0` desliga: as rotas LACUNA (`pessoas`, `confirmarLaudo`) dão 404 e nenhum campo LACUNA sai, como num back vivo (qual, diz `DUPLO_BACK`) |
| `DUPLO_BACK` | `dev` | Com as lacunas desligadas: `dev` imita o back da dev (d4f1cdb); `demonstracao`, o da demonstração (`origin/arthur-correcoes-back`) |
| `DUPLO_ESTADO` | `base` | Estado inicial: `base` ou `vazio` |
| `DUPLO_COOKIE_SEGURO` | desligado | `1` põe `secure` no cookie (o back de produção põe; o compose de desenvolvimento dele tira, como aqui) |

## Rotas de controle

Ficam fora de `/api` e não existem no back real. Não pedem sessão nem `Origin`.

| Rota | Corpo | Resposta |
|---|---|---|
| `POST /__duplo/reiniciar` | `{ "estado"?: "base" \| "vazio", "lacunas"?: boolean, "back"?: "dev" \| "demonstracao" }` | 204. Recria tudo: estado, sessões, caixa, relógio adiantado, limite de login e próximo envio. Sem `lacunas` ou sem `back`, volta ao padrão de `DUPLO_LACUNAS` e `DUPLO_BACK` |
| `POST /__duplo/proximo-envio` | `{ "cenario": string, "recusa"?: string }` | 204. O próximo envio de laudo segue o cenário (vale para um envio só). `recusa` troca o código do cenário `recusado` (um dos `RECUSAS` de `contrato/codigos.ts`) |
| `POST /__duplo/relogio` | `{ "avancarMs": number }` | 204. Adianta o relógio do duplo (sessões, links, códigos e leitura) |
| `GET /__duplo/caixa` | | `{ items: [{ arquivo, para, texto, criadoEm }] }`, do mais novo para o mais antigo |
| `GET /__duplo/estado` | | Resumo para depuração: estado, lacunas, relógio, contagens, crianças e documentos com cenário e status |
| `GET /__duplo/pessoas` | | As contas fictícias: chave, nome, e-mail, celular, tipo, perfil e aparelho confiável |
| `GET /__duplo/entrar?pessoa=<chave>&destino=<caminho>` | | 302 para o destino (padrão `/criancas`; só caminho local), com o cookie de uma sessão nova da pessoa, como se ela entrasse pelo aparelho confiável |
| `POST /__duplo/laudo` | `{ "cenario": string, "pessoa"?: chave, "childId"?: string, "ate"?: "lido" \| "conferido" }` | 201 `{ documentId, childId, status }`. Um laudo do cenário já lido (padrões: família, Benício, `lido`); com `conferido`, quem enviou decide como está no papel e confirma. Com as lacunas, laudo sem dúvida já sai conferido |

Corpo inválido numa rota de controle dá 400 com `{ "erro": "..." }`.

## Pessoas

Exportadas em `duplo/cenarios.ts` (`PESSOAS`, `CRIANCA`). Existem nos dois estados; só no `base` elas têm acesso à criança.

| Chave | E-mail | Celular | Tipo de conta | Perfil no `base` | Aparelho confiável | Observação |
|---|---|---|---|---|---|---|
| `familia` | familia@exemplo.test | +5500000000001 | responsavel | responsavel | aparelho-familia | Vínculo aprovado com Benício; nome da conta nulo |
| `medica` | medica@exemplo.test | +5500000000002 | profissional | profissional_tudo | aparelho-medica | Dra. Iolanda Ferraz Quintal, selo verificado (CRM) |
| `profissional` | profissional@exemplo.test | +5500000000003 | profissional | profissional_essencial | aparelho-profissional | Taíssa Moreira Valente, sem selo |
| `escola` | escola@exemplo.test | +5500000000004 | escola | escola | aparelho-escola | Escola Girassol de Exemplo |
| `visitante` | visitante@exemplo.test | +5500000000005 | visitante | visitante | aparelho-visitante | Concessão de visita, nível tudo |
| `revogado` | revogado@exemplo.test | +5500000000006 | profissional | revogado | aparelho-revogado | Rui Távora Lins, concessão revogada em 2024 |
| `nova` | nova@exemplo.test | +5500000000007 | responsavel | (nenhum) | aparelho-nova | Conta de família já criada, sem criança: a primeira tela é "Criar o histórico" |

Qualquer outro e-mail cria uma conta nova de responsável na primeira entrada, como no back.

**Estado `base`** (os dados de `maquetes/ideias/LEIA.md`): Benício Pedrassi Ervedal (nascido em 31/08/2017, `childId` `01926a00-0000-7000-8000-0000000000c1`) com:
- dois laudos da família, Quelvara, já conferidos por ela (coletas de 11/04/2023 e 17/10/2023: glicose de jejum, hemoglobina glicada, colesterol total e hemoglobina). O de abril a médica já conferiu também; o de outubro ainda espera por ela ("Conferir também"): é o cenário 9;
- o relatório de fonoaudiologia que Taíssa registrou à mão (data informada 05/09/2025);
- o hemograma da Lumeral (coleta 12/08/2024, 14 valores) que a médica enviou em 26/11/2026 e entrou conferido sem dúvida. Com ele, 14 exames: 4 com três pontos e 10 com um só;
- dois avisos: o da médica (18/11/2026), com o ciente da escola, e o da família (27/11/2026), novo;
- cinco observações da escola e o cartão "sobre a criança" em linhas "Título: texto".

A médica acompanha mais sete crianças (`OUTRAS_CRIANCAS` em `cenarios.ts`, nível tudo ou essencial, só para a lista); Leocádia Morvante Isquel tem dois laudos que a médica enviou e ainda não conferiu (`cena` e `unidade`). Na lista da médica, Benício tem 1 laudo esperando e Leocádia, 2. IDs fixos em `IDS_DO_ESTADO_BASE` (`estado-inicial.ts`). **Estado `vazio`:** as mesmas contas, nenhuma criança.

## Cenários de envio

Cada `POST /children/{id}/documents` segue um cenário. Ordem de escolha: o que foi pedido em `/__duplo/proximo-envio`; senão, a pista no próprio arquivo (o back nunca lê o nome do arquivo e o front manda o PDF cru, então o duplo procura `laudo01` ou `Quelvara` (vira `cena`) e `laudo02` ou `Lumeral` (vira `tudo-certo`) nos bytes do PDF ou num `Content-Disposition`, se vier); por fim, `cena`. Laudo enviado para outra criança que não o Benício sai com o nome dela impresso (o acervo é todo dele), menos no `nome-diferente`.

O andamento é função do relógio, calculado a cada pedido (nada roda sozinho). Marcos no relógio da leitura, desde o envio: `recebido` até 1,5 s; `limpando` até 3 s; `aguardando_leitura` (já com imagem) até 4,5 s; página `lendo`; página `pronta` em 9 s, e o documento vai a `aguardando_conferencia`. Um `GET /documents/{id}` a cada 2 segundos vê a sequência inteira.

| Cenário | Laudo | O que acontece |
|---|---|---|
| `cena` | 01 | A cena do vídeo. 2 páginas: na página 1 (17 valores, 15 sem dúvida) a hemoglobina glicada impressa 5,1 lida como 51 (`fora_da_faixa_plausivel`, referência "4,0 a 5,6 %") e o GAMA GT com nome não reconhecido (sem exame, só `nao_e_exame`); a página 2 (6 valores sem dúvida) fica pronta em 13,5 s. Confirmado com 5,1 e o GAMA GT fora da curva: 22 em Exames e 1 guardado sem gráfico |
| `unidade` | 02 | As plaquetas impressas 323 x10³/µL lidas como 353 (`fora_da_faixa_plausivel`). Com as lacunas, o item traz `unidadePadrao` /mm³ e `fatorDoPapel` 1000: a pessoa digita 323 e a correção vai como 323000, com `unidadeCorrigida` /mm³ |
| `barrado` | 01 | A hemoglobina glicada impressa 5,1 foi lida como 51: um item em `confirmar` por `fora_da_faixa_plausivel`, sem `valorPadrao` (e, no modo dev, sem `unidadePadrao`). "certo" dá 400; a pessoa corrige para 5,1 com `unidadeCorrigida` % (sem ela, no corrigido e no dev, 400). É a cena do vídeo |
| `pagina-inteira` | 01 | Os 17 itens em `confirmar`, sem valor padrão: 14 por `pagina_suspeita`, 2 por `fora_da_faixa_plausivel` (hemoglobina glicada lida 51, creatinina lida 42) e 1 por `unidade_incompativel` (insulina lida "uUl/mL") |
| `tudo-certo` | 02 | Nenhum item em dúvida. Com as lacunas entra conferido sem toque; sem elas, a página ainda precisa ser confirmada |
| `duas-paginas` | 01 | Página 2 (gerada) atrasada: fica pronta em 30 s. Dá para confirmar a página 1 enquanto a 2 lê |
| `sem-data` | 02 | Data da coleta em `confirmar` (`sem_data_de_coleta`, valor nulo): a confirmação pede `dataColeta` ou dá 400 `data_coleta_obrigatoria` |
| `nome-diferente` | 02 | Paciente lido como "Benicio Pedrasi Ervedal": `nomeConfere` falso (só aviso) |
| `sem-leitura` | 01 | A leitura da página falha: `sem_leitura_automatica`, que aceita `POST /documents/{id}/manual` |
| `recusado` | 01 | Recusado durante a limpeza (2,5 s) com `nao_abriu`, ou o código pedido. No modo dev aparece na linha do tempo de quem enviou, para sempre, com `recusa`; no da demonstração, não aparece; com as lacunas, aparece no alto para quem enviou, por 7 dias |
| `preso` | 02 | Fica em `lendo` para sempre, para a tela testar o limite de espera |
| `motor-fora` | | O envio responde 503 `motor_indisponivel` e nenhum documento nasce |
| `motor-ocupado` | | 503 `motor_ocupado` |
| `motor-falhou` | | 502 `motor_falhou` |
| `nao-reconhecido` | 01 | O motor pegou a linha "Idade" do cabeçalho como item: sem exame (`nome_nao_reconhecido`, `valor_nao_numerico`); só aceita `nao_e_exame` |
| `sem-unidade` | 02 | O "x10³/µL" dos leucócitos lido como "x103/µL": `unidade_incompativel`, sem valor padrão; aceita `corrigido` (em /mm³, com `unidadeCorrigida` /mm³) ou `nao_e_exame` |

Como no acervo real do motor, todo item em `confirmar` chega com `valorPadrao` e `unidadePadrao` nulos no modo dev; os itens em `aceitar` chegam com os dois. No modo da demonstração e no corrigido, o item em `confirmar` de exame reconhecido traz a `unidadePadrao` do catálogo (R4-1). O laudo 01 é do Laboratório Quelvara (coleta 19/03/2024) e o laudo 02, da Lumeral (coleta 12/08/2024). As leituras foram escritas à mão em `duplo/laudos.ts` com o texto impresso; as imagens estão em `duplo/acervo/` (páginas 1 dos dois laudos, recortadas do comparativo sem a faixa azul do topo; a página 2 do laudo 01 e os dois laudos antigos foram gerados a partir de HTML fictício com os mesmos valores das leituras). O catálogo de exames (`duplo/catalogo.ts`) é o do motor, versão 0.1.0.

## Lacunas

Com `DUPLO_LACUNAS` ligado, o duplo entrega o back corrigido que as telas esperam (pedidos de 28/11/2026, `maquetes/revisao/rodada-2.md`): tudo o que o back da dev já tem, mais o que o contrato marca como LACUNA. As regras abaixo são escolhas do duplo, para o front ter algo coerente até o back decidir. Os testes estão em `lacunas.test.ts`.

O que veio do back da dev (d4f1cdb) e vale nos modos corrigido e dev, como o back faz:
- `GET /me`: id, tipo de conta, nome da conta e se tem selo válido.
- `POST /documents/{id}/discard` (ação DescartarDocumento): a família descarta qualquer documento, até o que outra pessoa enviou; os outros, só o que enviaram (senão 404); a escola, nada. Estado final (também o já descartado), página confirmada ou registro à mão: 409 `pagina_ja_confirmada`. Nada se apaga: o documento vira `descartado` e passa a dar 404 no GET, nas leituras, na página, na decisão, na confirmação e no download, e sai da linha do tempo. O registro à mão e a validação continuam respondendo como o back (409 e 204).
- Decisão "corrigido": `unidadeCorrigida` obrigatória, igual à unidade padrão do catálogo, sem diferença de maiúsculas (400 `decisao_invalida` sem ela ou com outra). Exame fora do catálogo aceita qualquer unidade não vazia.
- A página do laudo da família abre para o profissional nível tudo, sem liberação; e para quem pode confirmar.
- `dispositivoCompartilhado` na entrada: sessão de 4 horas.

Só com as lacunas:
- `GET /children/{id}/people`, com a ação `ResumoECartao`: responsáveis aprovados e quem tem ou teve concessão. Nome nulo para responsável e visitante; escola, nível essencial e visitante não veem o nome nem o conselho dos outros (saber quem atende a criança já é dado de saúde); o nível dos outros só vai para a família; `ativo` falso para concessão revogada ou vencida.
- `GET /me/children`: `laudosAConferir` (os laudos que a pessoa enviou e aguardam a conferência dela, mais, para o nível tudo, os da família já conferidos que ela ainda não conferiu também).
- Leitura sem nenhuma dúvida (todos os itens em "aceitar", data aceita e nome que confere) entra conferida sem toque, em nome de quem enviou (decisão 1).
- `POST /documents/{id}/confirm` (decisão 2): confirma todas as páginas de uma vez, só depois de todas passarem pela leitura (antes, 404); 409 `decisoes_pendentes`, 409 `pagina_ja_confirmada`, 400 `data_coleta_obrigatoria` como na confirmação da página. A data informada fica gravada no cabeçalho do laudo.
- `POST /documents/{id}/validate` ("Conferir também", rota que já existe no back): só o profissional nível tudo (outros, 404), só laudo da família (409 `documento_de_profissional`). Com as lacunas, aparece em `conferencias` e tira a pendência. Quem validou também pode decidir, como no back (`CanConfirm`).
- A médica nível tudo muda um valor do laudo que a família conferiu (decisão do Arthur de 28/11/2026), antes do "Conferir também": `POST /readings/{id}/decision` com `corrigido`, exame reconhecido e a unidade padrão (outra decisão: 400 `decisao_invalida`; depois do "Conferir também": 409). A decisão passa a ser dela (`decididaPor` na leitura) e nasce um resultado novo com o nome dela, ligado ao anterior (`substituidoPor`), que sai da curva. Testes em `mudar-depois-da-familia.test.ts`. O documento diz `podeMudarDepoisDaFamilia`.
- Documento: as bandeiras do back da dev cruzadas com o estado (`podeConferir` só com o laudo lido esperando quem olha; `podeBaixar` só com cópia; `podeDescartar` só antes de confirmar; `podeAbrir` conta o laudo da família para o nível tudo), mais `podeConferirTambem`, `conferencias` (quem enviou, ao confirmar, e quem conferiu também), `childId` e `podeMudarDepoisDaFamilia`.
- Linha do tempo: ordem pela data do documento (coleta ou data informada; o que ainda não tem data fica no alto) e o cursor segue essa ordem; os campos do documento, mais `statusDoDocumento`, laboratório, data da coleta e `dataDoDocumento` (nulos em pendente de outra pessoa, ao contrário do back da dev, que manda), `itensAConferir`, `recusa` e `miniatura` (a primeira página em 96 x 132 px, embutida como `data:image/png`, de `acervo/miniaturas/`, para quem pode abrir).
- Leituras: `decididaPor` (quem guardou a decisão), `unidadePadrao` também no item em dúvida (a do catálogo, como na branch de correções), `fatorDoPapel` (a razão entre o valor convertido e o lido, ou a tabela de conversões em `rotas/exames.ts`; nulo para unidade ilegível) e `casasDecimais`.
- Ponto da série: `origem`, `podeAbrir`, `podeBaixar`, `conferencias` (`enviadoPor` já vem no modo dev).
- Escola: `cienteEm` de quem pede em cada aviso da rota da escola.
- Baixar: quem não pode leva 404 antes do código do dia (sem receber SMS).

## O que é diferente do back real

- O banco é a memória do processo: reiniciar ou derrubar apaga tudo.
- Só as rotas de `contrato/rotas.ts` existem. As outras rotas do back (convites, concessões, link de visita, segundo responsável, novo alerta, encerrar alerta, registro de acessos, fila do time, código pessoal, troca de canal) dão 404.
- O motor é simulado: não abre o PDF, segue o cenário. A "cópia limpa" baixada é um PDF de texto gerado na hora, que diz ser fictício.
- O back consulta o motor de 2 em 2 segundos (até 60 s sem mudança); o duplo calcula o andamento a cada pedido.
- Não há fila do time: histórico criado fica com vínculo `pendente` para sempre.
- Não há liberação de documento pela família, o interruptor da validação (o back vem com ele desligado), troca de canal (o 423 `downloads_travados` nunca sai) nem registro de acessos. A validação em si existe (`POST /documents/{id}/validate`).
- Só saem os avisos com segredo (link de entrada, código de aparelho, código do dia). Os avisos da fila do back (`PrimeiroAcesso`, `NovidadeNoHistorico`) não são gerados.
- Limite de login de 300 por minuto (o back usa 5) e cookie sem `secure`, por padrão.
- As respostas de `contrato/exemplos/` foram gravadas do back em 27/11 (608967d); os campos de d4f1cdb foram acrescentados à mão em 29/11, lidos no código (ConsultarDocumento.cs, LinhaDoTempo.cs, ExamesDaCrianca.cs, SerieDoExame.cs, MinhasCriancas.cs). `rotas.test.ts` compara com elas a forma do modo dev. Gravar de novo com `contrato/conferir-respostas.mjs` quando o back da dev rodar.
- Os erros do framework (401, 404 e 405 de rota, 400 e 415 de corpo, 429) seguem o formato do ASP.NET 10 com `AddProblemDetails` e `UseStatusCodePages`, inclusive o `traceId`. Isso foi escrito a partir do código do back e do comportamento conhecido do ASP.NET, sem conferir contra o back rodando.
- Todas as respostas levam `Content-Length` (o Kestrel manda JSON em blocos).
- O limite de 30 MB do Kestrel para corpo de outras rotas não foi imitado; só o teto de 50 MB do envio de laudo.
- Os IDs das leituras e resultados nascem a cada instância (uuid versão 7, como o back); os das pessoas, das crianças, dos laudos, dos avisos e de uma observação do `base` são fixos.

## Arquivos

| Arquivo | O que tem |
|---|---|
| `servidor.ts` | Liga o núcleo ao `node:http`, lê o acervo e grava a caixa de saída |
| `nucleo.ts` | O pipeline do back (origem, limite, sessão, rota, corpo, filtro de criança, código do dia) e a tabela das rotas. Puro: relógio injetado, sem rede |
| `controle.ts` | As rotas `/__duplo/*` |
| `http.ts` | Respostas no formato do ASP.NET, problemas, cookie, leitura de JSON e de formulário |
| `acesso.ts` | Matriz de permissões (os seis perfis), perfil na criança e as políticas de linha do banco |
| `motor.ts` | O motor simulado e o acompanhamento que o back faz dele |
| `conferencia.ts` | A gravação da confirmação de página |
| `cenarios.ts` | Pessoas, criança, tempos e cenários de envio |
| `laudos.ts` | As leituras escritas à mão |
| `catalogo.ts` | Catálogo de exames do motor |
| `estado-inicial.ts` | Os estados `base` e `vazio` |
| `laudo-pronto.ts` | Monta um laudo já lido, conferido, registrado à mão ou validado (estado inicial e `POST /__duplo/laudo`) |
| `rotas/*.ts` | Um arquivo por módulo do back: entrada, crianças, documentos, exames, linha do tempo, alertas e escola, downloads |
| `pdf.ts` | O PDF só de texto do back |
| `acervo/` e `acervo/miniaturas/` | As páginas dos laudos e as miniaturas delas (geradas com o PIL a partir das páginas, em tons de cinza) |
| `teste-apoio.ts` e `*.test.ts` | Testes do Vitest (rodam com `npm test`); `lacunas.test.ts` cobre o back corrigido; `backs.test.ts`, o que muda entre os três modos |
