# Revisão v4: fluxos de ponta a ponta das maquetes

Revisor adversarial de fluxo, 28/11/2026, branch `arthur`, só leitura.

Material lido: `web/maquetes/07-o-fio.html`, `10-enviar.html`, `20-conferir.html`, `30-linha-do-tempo.html`, `40-exames.html`, `50-escola.html`, `60-entrar.html` (texto de cada quadro extraído por script e capturas PNG de `scratchpad/cap/`), `web/maquetes/LEIA.md`, `web/maquetes/ideias/LEIA.md`, `web/PRODUCT.md`, `sessao/memoria/front-decisoes-de-produto-do-arthur.md`, `sessao/continuar-daqui.md` e o Excalidraw `sessao/referencias/mapa-de-navegacao-v5.excalidraw` (113 textos, 104 caixas e 89 setas; fluxos reconstruídos pelas setas ligadas).

Convenção: `30 cheia-c` quer dizer o quadro `data-tela="cheia-c"` de `30-linha-do-tempo.html`. Texto entre aspas é cópia exata da tela, da legenda ou do Excalidraw.

Resumo: 56 achados, sendo 7 que bloqueiam o fluxo, 24 importantes e 25 menores (seção 6).

---

## 1. Passo do Excalidraw contra quadro

Situação: **coberto**, **parcial** (existe, mas falta um caso ou um aparelho), **divergente** (existe, mas diferente do que o Arthur desenhou), **nenhum** (nenhum quadro cobre), **fora** (fora do MVP por decisão ou falta de back, já registrado).

### Fluxo 1: Envio de exame (Profissional de Saúde), moldura verde

| # | Passo do Excalidraw (texto exato, resumido) | Quadro que cobre | Situação |
|---|---|---|---|
| 1.1 | ENTRADA: "Tela 'Linha do Tempo' da criança, profissional já com acesso concedido." | 07 inicio-c, 30 cheia-c | coberto |
| 1.2 | USUARIO: "Toca '+ Enviar documento' e escolhe foto (vira PDF no aparelho, sem passar pela galeria) ou um PDF já existente." | 10 escolher-c ("Escolher PDF"), 10 escolher-t ("Fotografar" e "Escolher PDF") | parcial: a legenda de escolher-t diz que "Fotografar" "depende de uma etapa futura" e "só 'Escolher PDF' funciona" |
| 1.3 | "Sem internet, o app avisa e espera." | nenhum. A tabela de textos de 10 diz para "rede": "O envio não chegou. Confira a internet e tente de novo." | nenhum, e o texto contradiz o "espera" |
| 1.4 | SISTEMA: "Upload em andamento: 'Enviando -> Limpando -> Lendo'. O original fica trancado" | 10 lendo-c/t: "Recebido", "Preparado para a leitura", "Lendo" | parcial: não há quadro de "Enviando" (arquivo subindo) |
| 1.5 | BLOQUEIO: "Falha (acima de 50MB, acima de 100 páginas, cota diária de 50 envios/300 páginas estourada, erro na limpeza): vira 'recusado', original apagado na hora, aviso claro" | 10 recusa-c (50 MB, antes de enviar), 10 recusa-t (nao_abriu); os outros só na tabela de textos | parcial |
| 1.6 | SISTEMA: "Página sem texto reconhecido pelo porteiro vira 'sem leitura automática' - não trava o restante do documento (D42)." | 10 sem-leitura-c/t, só com documento de 1 página | parcial: falta o documento com uma página lida e outra não |
| 1.7 | USUARIO: "Nesse caso, digita a data e o tipo na mão." | 10 sem-leitura-c ("Registrar"), sem-leitura-t | coberto |
| 1.8 | SISTEMA: "Teto mensal de gasto com IA atingido: documento fica 'aguardando leitura', sem prazo certo. Usuário é avisado e pode sair da tela." | 10 demorando-c | parcial: só computador |
| 1.9 | SISTEMA: "IA extrai os itens com a frase de origem destacada. Se o nome encontrado diverge do cadastro da criança, avisa antes de salvar." | frase destacada: nenhum (D18 descartou); nome: 20 nome-c | divergente (frase) e parcial (nome só no computador) |
| 1.10 | USUARIO: "Tela de conferência: por item, toca 'Certo', 'Corrigir' ou 'Não é exame'. Item suspeito ou sem frase de origem trava a página até decidir." | 20 cena-c/t, guardado-c/t, decidido-c/t, pagina-inteira-c/t, erro-c, sem-data-c/t | divergente: não existe "Certo"; "Corrigir" virou campo com "Guardar"; para nome não reconhecido "Não é exame" virou "Deixar de fora da curva" |
| 1.11 | USUARIO: "Medicação e alergia pedem confirmação extra, separada, item por item." | nenhum | fora (MVP só tem laudo de exame) |
| 1.12 | SISTEMA: "Página confirmada: valor entra no histórico. Documento vira 'conferido' na linha do tempo, com link para a cópia limpa." | 20 confirmado-c/t | parcial: na linha do tempo o registro conferido não tem link nenhum (achado 2) |

### Fluxo 2: Exames em curva (Médico / Responsável, nível 'tudo'), moldura verde

| # | Passo | Quadro | Situação |
|---|---|---|---|
| 2.1 | ENTRADA: "Aba 'Exames' - oculta para perfis de escola e instrutor, mesmo com nível alto (D79)." | navegação "Exames" em 30 e 40; 40 escola-c | coberto |
| 2.2 | USUARIO: "Vê a lista de cards de exames, cada um com o último valor e a data. Toca no card do exame desejado." | 40 lista-c/t | parcial: os 10 exames "Com um valor só" não são link e não abrem |
| 2.3 | SISTEMA: "Gráfico de série temporal. Referência do laudo aparece como texto ... Sistema nunca marca 'alto' ou 'baixo' (D78)." | 40 curva-c/t, unidades-c | coberto |
| 2.4 | USUARIO: "Toca num ponto do gráfico: balão com data, valor, laboratório e o documento que originou aquele ponto." | 40 ponto-c/t | coberto |
| 2.5 | SISTEMA: "'Ver documento' só habilita se o documento é do próprio profissional, ou foi liberado pela família para ele" | 40 ponto-c (documento da própria médica) | coberto no caso habilitado |
| 2.6 | BLOQUEIO: "Sem autoria nem liberação: botão fica desabilitado, com o texto 'disponível só pra quem enviou, ou após liberação da família' - nunca escondido sem explicação." | nenhum em 40 (a médica tocando o ponto de 17/10/2023, que a família enviou, não tem quadro) | nenhum |
| 2.7 | BLOQUEIO: "'Baixar PDF' só aparece pro profissional que enviou aquele documento, ou para a família" | 40 ponto-c mostra "Baixar o laudo" para quem enviou | parcial: o caso escondido não tem quadro |
| 2.8 | USUARIO: "Baixar pede o código do dia (segunda confirmação) antes de liberar o arquivo." | 40 baixar-c, baixar-erro-c, baixar-travado-c | parcial: só computador |
| 2.9 | SISTEMA: "Download fica registrado no histórico de acessos da criança, visível à família." | texto de 40 baixar-c | coberto |

### Fluxo 3: Tela da Escola (visão essencial), moldura verde

| # | Passo | Quadro | Situação |
|---|---|---|---|
| 3.1 | ENTRADA: "Aba 'Escola' - perfil escola ou instrutor, nível 'essencial' por padrão." | 50 inicio-c/t | divergente: não é aba, é a casa da criança com topo grande e "Sem navegação de seções" |
| 3.2 | SISTEMA: "Cabeçalho: nome e foto da criança, resumo do topo e alertas ativos" | topo grande de 50 (nome, sem foto), avisos no corpo | parcial |
| 3.3 | SISTEMA: "Card 'Sobre a criança': diagnóstico, forma de comunicação, gatilhos" | cartão com "Comunicação", "O que acalma", "Numa crise", "Restrição alimentar" | divergente: sem diagnóstico e sem gatilhos |
| 3.4 | BLOQUEIO: "Exame, curva, valor e documento completo ficam fora do alcance" | 40 escola-c | coberto |
| 3.5 | "Decisão: 'professor de educação especial' tem acesso aos Laudos porém não aos exames" | nenhum | fora (sub-papel não existe no back) |
| 3.6 | USUARIO: "Em 'Alertas' endereçados à escola, toca 'Ciente' em cada aviso" | 50 alerta-c/t, ciente-c | coberto (a tela diz "Aviso", nunca "Alerta") |
| 3.7 | USUARIO: "Em 'Observações da escola', toca '+ Nova observação', escreve o texto e toca 'Salvar'." | 50 observacao-c/t, guardada-c, limite-c, falhou-c | coberto com "Guardar observação" e tema obrigatório |
| 3.8 | SISTEMA (aberto): "Quem exatamente vê essa observação vai ser só a família ou também para os profissionais com o nível 'tudo'." | nenhum quadro mostra a observação para família ou médica | nenhum |

### Fluxo 4: Linha do Tempo Completa, moldura verde, "Essa tela entrará como primeira tela ao abrir aplicativo"

| # | Passo | Quadro | Situação |
|---|---|---|---|
| 4.1 | ENTRADA: "Aba 'Linha do Tempo' - qualquer perfil com acesso à criança." | 30 (todos), 07 inicio-c/t | coberto, menos para a escola (50 não tem linha do tempo; 40 escola-c tem o link "Linha do tempo") |
| 4.2 | SISTEMA: "Card 'Última sessão' no topo" | nenhum; no lugar há a constelação, "Sobre a criança" e "Exames com mais de um ponto" | fora (sem back), e o topo ficou diferente do desenhado |
| 4.3 | USUARIO: "Toca no filtro, no topo, para escolher um tipo de registro ou um profissional específico (passo opcional)." | 30 filtro-c: toca "Família" na constelação | divergente: filtra por grupo, não por tipo nem por profissional; só no computador |
| 4.4 | SISTEMA: "Lista de cards, do mais recente ao mais antigo. 'Tudo' vê tudo; 'essencial', escola, visitante e revogado veem só os próprios registros." | 30 cheia-c/t, essencial-c/t, muitas-c | coberto |
| 4.5 | USUARIO: "Toca num card para expandir o registro (SOAP)" | 30 registro-c/t, manual-c, como tela separada | divergente e sem caminho: o card não tem ação (achado 2) |
| 4.6 | SISTEMA: "Registro corrigido depois mostra selo 'atualizado'" | nenhum | fora (sem rota) |
| 4.7 | BLOQUEIO: "'Baixar linha do tempo em PDF' só aparece pro responsável (D30)." | 30 familia-c ("Baixar a linha do tempo em PDF") | parcial: some em 30 cheia-t (a mãe no telefone) |
| 4.8 | USUARIO: "Responsável toca 'Baixar linha do tempo em PDF' e confirma o código do dia." | nenhum | nenhum |
| 4.9 | SISTEMA: "PDF gerado só com o que aquele nível pode ver; download registrado" | nenhum | nenhum |

### Fluxo 5: Entrar no App

| # | Passo | Quadro | Situação |
|---|---|---|---|
| 5.1 | ENTRADA: "Pessoa abre o link do convite ou o app direto, ainda sem sessão ativa." | 60 entrar-c/t | coberto |
| 5.2 | USUARIO: "Digita o e-mail e toca 'Entrar'." | 60 entrar-c/t: e-mail e "Celular, com DDD", botão "Pedir o link" | divergente (decisão em aberto: o back exige celular) |
| 5.3 | SISTEMA: "manda o link por e-mail (D66)." | 60 enviado-c/t | coberto |
| 5.4 | USUARIO: "Abre o e-mail, toca o botão 'Entrar' no link ... Link dura 15 minutos, uso único." | 60 link-t, vencido-t | parcial: não há link-c |
| 5.5 | BLOQUEIO: "Aparelho novo: sistema pede código de 6 dígitos" | 60 codigo-c/t | coberto |
| 5.6 | USUARIO: "Digita o código recebido pelo outro canal" | 60 codigo-c/t, codigo-erro-c | coberto |
| 5.7 | SISTEMA: "Sessão criada, aparelho registrado como confiável por 30 dias." | nenhum quadro mostra para onde "Entrar" leva | nenhum |
| 5.8 | SISTEMA: "Perdeu os dois canais: entra em contato com o suporte" | nenhum | nenhum |

### Fluxo 6: Criar o Histórico

| # | Passo | Quadro | Situação |
|---|---|---|---|
| 6.1 | ENTRADA: "Primeiro responsável, recém logado, sem nenhuma criança cadastrada ainda." | 60 uma-c | parcial: só computador; a mãe usa telefone |
| 6.2 | USUARIO: "Toca 'Criar histórico' e preenche nome e data de nascimento" | 60 criar-c/t | coberto |
| 6.3 | USUARIO: "Envia foto/PDF de um documento que comprove o vínculo ... e um documento próprio (D67)." | 60 criar-c/t | coberto |
| 6.4 | SISTEMA: "Fica 'aguardando conferência' - ainda não dá pra convidar profissional." | 60 aguardando-c/t | coberto (texto "O time está conferindo o vínculo") |
| 6.5 | SISTEMA: "Time confere à mão" | não se aplica | fora |
| 6.6 | SISTEMA: "Vínculo aprovado: histórico criado, responsável vira 'guardian'." | nenhum (só 60 recusado-c, e sem recusado-t) | nenhum |
| 6.7 | ABERTO: segundo responsável | nenhum | fora |

### Fluxo 11: Telas de Apoio

| # | Passo | Quadro | Situação |
|---|---|---|---|
| 11.1 | USUARIO: "Acesso a mais de uma criança: toca 'Trocar criança' na tela inicial e escolhe entre as crianças da lista" | 60 criancas-c/t | parcial: a lista existe, mas nenhuma tela com criança tem "Trocar criança" |
| 11.2 | código ou QR pessoal | nenhum | fora |
| 11.3 | "Aceitar convite" | nenhum | fora (contas por roteiro de preparação) |
| 11.4 | "Responsável edita o card 'Sobre a criança' e salva uma nova versão" | 30 familia-c ("Atualizar"), 30 vazia-t ("Escrever"), sem tela de edição | nenhum |
| 11.5 | trocar canal perdido | nenhum (40 baixar-travado-c só cita a troca) | fora |
| 11.6 | USUARIO: "Toca 'Sair' pra derrubar a sessão no aparelho atual" | 60 sair-c | parcial: nenhuma tela com criança tem "Sair" |
| 11.7 | fila do time | nenhum | fora |

### O que as maquetes têm e o Excalidraw não pede

- Tela de escolher arquivo com limites (10 escolher-c/t) e prévia antes de enviar (10 previa-c/t). A prévia é decisão posterior do Arthur; a tela de escolher é um passo a mais.
- "Continuar esperando" depois de 6 minutos (10 demorando-c) e falha do leitor antes de nascer o documento (10 falha-c).
- Os 15 valores aceitos recolhidos, abertos com "Ver" e corrigíveis (20 aberto-c); página inteira em dúvida (20 pagina-inteira-c/t); data da coleta a informar (20 sem-data-c/t); erro de conexão ao guardar (20 erro-c).
- A médica olhando um laudo que a família enviou (20 familia-c e 30 pendente-c), no lugar do Fluxo 10 ("Validar documento").
- A constelação de quem cuida no topo da linha do tempo, usada como filtro por grupo (30 filtro-c).
- "Sobre a criança" e "Exames com mais de um ponto" na linha do tempo (no Excalidraw o cartão só aparece no Fluxo 3).
- Registro à mão aberto pela médica (30 manual-c), histórico longo com "Ver registros mais antigos" (30 muitas-c), carregando e erro (30).
- Referências impressas diferentes (40 unidades-c), código do dia errado e downloads travados (40).
- Tema obrigatório da observação, limite de 1.000 caracteres e falha ao guardar (50).
- Celular obrigatório no login, os passos "Link pedido", link vencido, vínculo recusado, "Criar o histórico de outra criança" e uma tela de confirmação para sair ("Sair neste computador?") (60).
- Selo "Aguardando confirmação" com a estrela (pedido do Arthur em 28/11, não está no Excalidraw).

---

## 2. As cinco travessias

### a. Dra. Iolanda, computador

| # | De | Ação (texto exato) | Para | Situação |
|---|---|---|---|---|
| 1 | 60 entrar-c | digita e-mail e celular; clica "Pedir o link" | 60 enviado-c | ok |
| 2 | 60 enviado-c | fora do app: abre o e-mail e clica o link | tela do link no computador | FALTA: só existe 60 link-t |
| 3 | (link) | clica "Entrar" | 60 codigo-c | ok pela própria codigo-c ("Link aberto neste computador. Você tocou em Entrar.") |
| 4 | 60 codigo-c | digita o código; clica "Entrar" | ? | FALTA: nenhum quadro diz o destino. Pela legenda de 60 uma-c, com 3 crianças vai a 60 criancas-c |
| 5 | 60 criancas-c | clica "Abrir a linha do tempo" no Benício | 30 cheia-c | ok (mas cheia-c já tem o laudo de hoje; não há a linha do tempo de antes do envio) |
| 6 | 30 cheia-c | clica "Enviar documento" | 10 escolher-c | ok |
| 7 | 10 escolher-c | clica "Escolher PDF", escolhe o arquivo, clica Abrir no seletor | 10 previa-c | ok |
| 8 | 10 previa-c | clica "Enviar" | 10 lendo-c | FALTA o quadro do arquivo subindo; o PDF tem "2 páginas" |
| 9 | 10 lendo-c | espera | 20 cena-c | FALTA a transição: nenhum quadro mostra a leitura terminando e a tela virando conferência. 10 diz "Página 2 de 2", 20 diz "Página 1 de 1, 17 valores lidos" |
| 10 | 20 (campo vazio) | digita "5,1"; clica "Guardar" | 20 guardado-c | FALTA o quadro do barrado com o campo vazio (cena-c já traz "5,1") |
| 11 | 20 guardado-c | clica "Deixar de fora da curva" (única saída) | 20 decidido-c | ok, mas é um clique sem escolha |
| 12 | 20 decidido-c | clica "Confirmar página" | 20 confirmado-c | ok; FALTA a página 2 do PDF enviado em 10 |
| 13 | 20 confirmado-c | clica "Ver os exames" | ? | FALTA: destino não dito (lista? só os exames deste laudo?) |
| 14 | 40 lista-c | clica "Hemoglobina glicada (HbA1c)" | 40 curva-c | FALTA: a curva tem 3 pontos ("3 valores conferidos, de 11/04/2023 a 12/08/2024") e o 5,1 de 19/03/2024 não aparece em nenhum quadro |
| 15 | 40 curva-c | clica "Linha do tempo" (navegação à direita do topo curto) | 30 | FALTA a linha do tempo com o laudo de hoje já "Conferido" |

Contagem: 16 cliques e 4 digitações (e-mail, celular, código, "5,1"), em 13 telas (entrar, link pedido, link, código, crianças, linha do tempo, escolher, prévia, lendo, conferir com 4 estados, lista de exames, curva, linha do tempo). Já logada e com aparelho conhecido: 11 cliques do passo 6 ao 15, em 8 telas.

Onde cortar:
- "Enviar documento" abre direto o seletor do sistema (ou aceita o PDF solto na linha do tempo) e cai na prévia: some 10 escolher-c. Menos 1 tela e 1 clique.
- GAMA GT só tem uma saída ("Deixar de fora da curva"). Se a decisão puder ir junto com "Confirmar página", menos 1 clique (precisa de acordo com o Kristen, porque a decisão grava autor).
- "Ver os exames" leva direto à curva do valor corrigido, ou cada linha de "16 valores entraram..." vira link. Menos 1 clique.
- "Exames com mais de um ponto" na linha do tempo vira link para a curva (hoje é `<li>` sem ação). Menos 1 clique sempre que ela vier da linha do tempo.
- Lembrar a última criança aberta e pular 60 criancas-c ao entrar. Menos 1 clique por entrada.

### b. A mãe, telefone, primeira vez

| # | De | Ação | Para | Situação |
|---|---|---|---|---|
| 1 | 60 entrar-t | "Pedir o link" | 60 enviado-t | ok |
| 2 | e-mail | abre o link | 60 link-t | ok |
| 3 | 60 link-t | "Entrar" | 60 codigo-t | ok |
| 4 | 60 codigo-t | "Entrar" | tela de primeiro acesso | FALTA: não há uma-t (60 uma-c é computador) |
| 5 | (uma-t) | "Criar o histórico" | 60 criar-t | ok |
| 6 | 60 criar-t | "Enviar para conferir" | 60 aguardando-t | ok; criar-t não tem "Cancelar" (criar-c tem) |
| 7 | 60 aguardando-t | só "Sair deste celular"; "A decisão aparece aqui. Não mandamos aviso: entre de novo para ver." | ? | FALTA o estado aprovado: só há recusado-c, e no computador |
| 8 | (aprovado) | entra de novo | 30 vazia-t | suposto, não desenhado |
| 9 | 30 vazia-t | "Enviar o primeiro documento" | 10 escolher-t | ok |
| 10 | 10 escolher-t | o botão principal "Fotografar" não funciona hoje; toca "Escolher PDF" | 10 previa-t | parede no principal; sem "Voltar" |
| 11 | 10 previa-t | "Enviar" | 10 lendo-t | sem "Voltar" na prévia; FALTA o envio subindo |
| 12 | 10 lendo-t | espera | 20 cena-t | FALTA a transição; mesma divergência de páginas |
| 13 | 20 cena-t | digita "5,1", "Guardar" | 20 guardado-t | sem "Voltar"; teclado não desenhado |
| 14 | 20 guardado-t | "Deixar de fora da curva" | 20 decidido-t | sem "Voltar" |
| 15 | 20 decidido-t | "Confirmar página" | 20 confirmado-t | ok |
| 16 | 20 confirmado-t | "Ver na linha do tempo" | 30 | FALTA a linha do tempo com 1 registro conferido |
| 17 | 30 | tocar no registro para ver | 30 registro-t | FALTA: o card não tem ação; registro-t não tem entrada |
| 18 | 30 | doca "Exames" | 40 | FALTA: depois do primeiro laudo todos os exames têm um valor só; lista-t mostra 4 curvas e vazio-t mostra nada |

### c. A mãe envia, a médica abre depois

| Momento | O que a mãe vê | O que a médica vê | Batem? |
|---|---|---|---|
| Logo depois do envio | 30 cheia-t: "Laudo de exames, Laboratório Quelvara", "Coleta em 19/03/2024", selos "Aguardando confirmação" e "Enviado pela família", botão "Conferir 2 valores" | 30 pendente-c: "Laudo de exames" (sem laboratório nem data), selos "Enviado pela família" e "Aguardando confirmação", "Quem enviou confere os valores. Quando a família confirmar, aparecem aqui o laboratório e a data da coleta, e os valores entram nas curvas." Sem botão | o selo bate; o título não. A médica não tem como abrir |
| Médica tenta abrir | não se aplica | 20 familia-c, sem entrada por nenhum quadro. Topo "Aguardando a família conferir", título "Aguardando a família conferir", selo "Aguardando confirmação" no mesmo quadro; à esquerda "Por enquanto, só a família vê este laudo. Ele aparece aqui se a família liberar o laudo para você." | não: dois nomes para o mesmo estado, e a tela diz que só a família vê enquanto a médica está vendo. "Liberar" não tem tela |
| Mãe conferindo | 20 cena-t, guardado-t, decidido-t: "Ao confirmar, a página entra na linha do tempo como conferida pela família e 16 valores vão para as curvas." | nada | ok |
| Depois de confirmar | 20 confirmado-t: "Coleta em 19/03/2024. Conferido pela família." | registro como os antigos de 30 cheia-c: "Conferido pela família." com selos "Enviado pela família" e "Conferido"; na curva (40 curva-c) o ponto é igual aos dela, só a tabela diz "A família, que enviou" | o texto bate, mas contraria a decisão do Arthur: o laudo da família devia entrar "ainda sem conferência do médico, para o médico saber e conferir também" |
| A mãe olhando os próprios laudos | 30 cheia-t: "Conferido por você."; 30 familia-c: "Enviado e conferido por você."; 20 confirmado-t: "Conferido pela família." | não se aplica | não: três formas para a mesma pessoa |
| O caso inverso (a médica envia, a mãe olha) | nenhum quadro | 30 cheia-c | nenhum quadro mostra o que a família vê quando o laudo pendente é da médica. 07 e 30 mostram o mesmo laudo de 27/11 como "Enviado hoje por você, Dra. Iolanda" no computador e "Enviado pela família" no telefone, sem a legenda dizer que são cenários diferentes |

### d. Taíssa, nível essencial, não verificada

| # | De | Ação | Para | Situação |
|---|---|---|---|---|
| 1 | 60 entrar-c | "Pedir o link", link, código | ? | mesmo buraco do destino |
| 2 | 30 essencial-c/t | vê "1 registro, enviado por você", "Sobre a criança", "Avisos para você: Nenhum agora." | | ok |
| 3 | 30 essencial-c | "Ver o documento" | ? | FALTA: 30 manual-c é a visão da médica ("A página do documento: Abre para quem enviou e para a família"); não há a página aberta para quem enviou |
| 4 | 30 essencial-c | "Enviar documento" | 10 | ok até ler |
| 5 | 10 lendo | leitura termina | 20 | PAREDE: o back devolve 404 nas leituras para o nível essencial (`sessao/continuar-daqui.md`, Anexo B: "o profissional essencial envia e confirma, mas recebe 404 ao pedir as leituras do que enviou"). Quem envia confere, então o laudo dela fica "Aguardando confirmação" para sempre. Nenhum quadro |
| 6 | 30 essencial-c | sair, trocar de criança | | PAREDE: não existe |
| 7 | 30 essencial-c | entender "não verificado" | | nada explica a ela o que o selo quer dizer nem como deixa de valer |
| 8 | 30 essencial-c | escrever um aviso | | não existe botão (o Fluxo 9 está fora do MVP, mas a escola lê avisos de profissional em 50) |

### e. A professora, computador da escola e telefone

| # | De | Ação | Para | Situação |
|---|---|---|---|---|
| 1 | 60 entrar-c | e-mail e celular da escola, "Pedir o link", link, código | ? | nenhum quadro da escola entrando; o código vai para o celular da conta da escola |
| 2 | (várias crianças) | 60 criancas-c: "Escolha uma para abrir a linha do tempo", "Abrir a linha do tempo" | 50 inicio-c | rótulo errado: para a escola o destino é a tela da escola |
| 3 | 50 alerta-c | lê "Aviso da família, hoje às 7h40"; clica "Ciente" | 50 ciente-c | ok |
| 3t | 50 alerta-t | "Ciente" | ? | FALTA ciente-t |
| 4 | 50 ciente-c | "Nova observação" | 50 observacao-c | ok |
| 5 | 50 observacao-c | escolhe "Rotina", escreve, "Guardar observação" | 50 guardada-c | ok |
| 5t | 50 observacao-t | "Guardar observação" | ? | FALTA guardada-t |
| 6 | 50 guardada-c | sair da conta no computador compartilhado | | PAREDE: 50 não tem "Sair"; o aparelho fica confiável por 30 dias (Excalidraw 5.7) |
| 7 | 50 | voltar à lista de crianças | | PAREDE: 50 não tem "Trocar criança" nem navegação |

---

## 3. Navegação, quadro a quadro

| Arquivo e quadros | Voltar | Trocar criança | Sair | Exames | Linha do tempo | Topo |
|---|---|---|---|---|---|---|
| 07 inicio-c, 30 cheia/vazia/filtro/familia/pendente/carregando/erro-c | não se aplica | não | não ("Dra. Iolanda Ferraz Quintal" é `<span>`) | "Exames" à esquerda, ao lado da marca | atual | grande, ok |
| 07 inicio-t, 30 cheia-t, vazia-t | não se aplica | não | não | doca | doca | grande, sem "quem usa" |
| 30 essencial-c/t | não se aplica | não | não | sem (ok) | sem navegação | grande, ok |
| 30 registro-c, manual-c | "Voltar à linha do tempo" | não | não | só "Ver os exames deste laudo" | sim | curto, ok |
| 30 registro-t | "Voltar" (doca) | não | não | "Ver os exames deste laudo" | "Voltar" | curto, ok |
| 30 muitas-c | não se aplica | não | não | à direita (topo vira curto ao rolar) | atual | curto ao rolar |
| 10 todos -c, 20 todos -c, 07 conferir-c | "Voltar à linha do tempo" | não | não | só 20 confirmado-c ("Ver os exames") | sim | curto, ok |
| 10 escolher-t, previa-t, recusa-t, sem-leitura-t | NENHUM | não | não | não | não | curto |
| 10 lendo-t | "Voltar à linha do tempo" (doca) | não | não | não | sim | curto |
| 20 cena-t, guardado-t, decidido-t, pagina-inteira-t, sem-data-t, 07 conferir-t | NENHUM | não | não | não | não | curto |
| 20 confirmado-t | "Ver na linha do tempo" | não | não | "Ver os exames" | sim | curto |
| 40 -c | "Todos os exames" (na curva) | não | não | à direita, "Linha do tempo  Exames" | à direita | curto, ok |
| 40 -t | "Todos os exames" | não | não | doca | doca | curto, ok |
| 40 escola-c | "Ir para a tela da escola" | não | não | não | "Escola  Linha do tempo" à direita | curto |
| 50 inicio, alerta, ciente, guardada, vazio (c e t) | não se aplica | não | não | não (ok) | não | GRANDE, contra LEIA ("Em tela de seção (Exames, Escola), a navegação vai à direita") |
| 50 observacao-c, limite-c, falhou-c | "Voltar sem guardar" (no topo) | não | não | não | não | curto |
| 50 observacao-t | "Voltar sem guardar" (no corpo, não na doca) | não | não | não | não | curto |
| 50 sem-acesso-c | "Ver minhas crianças" | sim | não | não | não | próprio |
| 60 criancas-c | não | é a lista | "Sair" | não | "Abrir a linha do tempo" | céu |
| 60 criancas-t | não | é a lista | NÃO | não | "Abrir a linha do tempo" | céu |
| 60 uma-c, aguardando-c, recusado-c | não | não | "Sair" | não | não | céu |
| 60 aguardando-t | não | não | "Sair deste celular" | não | não | céu |
| 60 criar-c / criar-t | "Cancelar" / NENHUM | não | não | não | não | céu |
| 60 sair-c | "Voltar à linha do tempo" (mesmo vindo de criancas-c) | não | "Sair" | não | sim | céu |

Respostas diretas:
- O telefone não tem como voltar em 9 telas de tarefa (10 escolher-t, previa-t, recusa-t, sem-leitura-t; 20 cena-t, guardado-t, decidido-t, pagina-inteira-t, sem-data-t). A própria regra de `LEIA.md` cria o buraco: "em tela de tarefa a doca é da ação da tarefa", sem lugar para a volta. 30 registro-t já resolveu ("Voltar" à esquerda na doca); basta copiar.
- Trocar de criança e sair: nenhuma tela com criança tem. Só se sai pelas telas de 60 que não têm criança.
- A navegação não é a mesma coisa em todos os arquivos: à esquerda no topo grande (30), à direita no topo curto (40), ordem "Escola, Linha do tempo" em 40 escola-c contra "Linha do tempo, Exames" no resto, nenhuma em 50.
- Topos: seguem a regra, menos 50 (topo grande numa tela que `LEIA.md` chama de "tela de seção") e 30 cheia-t (topo grande sem "quem usa").

---

## 4. Tabela de termos

| Conceito | Variante | Onde aparece |
|---|---|---|
| Estado do laudo antes da decisão | "Aguardando confirmação" | selo em 07, 30, 40 aguardando-c, 20 familia-c |
| | "Aguardando a família conferir" | 20 familia-c, topo e título, no mesmo quadro do selo acima |
| | "aguardando conferência" | Excalidraw Fluxo 6 (vínculo); código `aguardando_conferencia` |
| | "Aguardando leitura" / "Esperando o leitor" | 10 demorando-c |
| Estado final | "Conferido" | selo em 07, 30, 20 confirmado |
| | "Não confirmado" | 30 muitas-c, sem tela que leve a ele |
| Ação de abrir a conferência | "Conferir 2 valores" | 07, 30, 40 aguardando-c |
| Ação final | "Confirmar página" | 07, 10 lido-c, 20 |
| Corrigir um valor | "Corrigir" | Excalidraw 1.10; 20 aberto-c ("Glicose 82 mg/dL Corrigir") |
| | campo "Valor que está no laudo" e "Guardar" | 07 e 20 cena, pagina-inteira |
| | "Mudar" | 20 guardado, decidido, nome, sem-data |
| Decisão `nao_e_exame` | "Não é exame" | Excalidraw; 20 cena-c (item HbA1c), pagina-inteira |
| | "Deixar de fora da curva" | 20 cena-c, guardado-c/t (item GAMA GT) |
| | "fica de fora da curva" / "fora da curva" | 20 decidido-c / decidido-t |
| Aviso para a escola | "Aviso da família", "Aviso de profissional de saúde", "1 aviso ativo" | 50 |
| | "Avisos para você" | 30 essencial-c |
| | "Alertas", "Novo alerta", "Encerrar alerta" | Excalidraw Fluxos 3 e 9; códigos de quadro `alerta-c`, `alerta-t`; PRODUCT.md "alertas com 'Ciente'" |
| Salvar a observação | "Guardar observação" | 50 |
| | "Salvar", "+ Nova observação" | Excalidraw 3.7 |
| Documento | "laudo" | 10 lendo ("Laudo enviado"), 20, 30 ("Ver o laudo") |
| | "documento" | 10 topo ("Novo documento"), 10 sem-leitura ("Documento enviado"), 30 essencial e 40 ponto ("Ver o documento") |
| | "arquivo" | 10 recusa ("O arquivo não foi aceito", "Enviar outro arquivo") |
| | "cópia" | 30 registro-t ("Baixar a cópia") |
| Ver o original | "Ver o laudo" | 07 e 30 cheia-c, familia-c |
| | "Ver o documento" | 30 essencial-c/t, 40 ponto-c/t, 40 baixar-travado-c |
| | "Ver documento" | Excalidraw 2.5 |
| Baixar | "Baixar o laudo" | 40 ponto-c |
| | "Baixar" | 40 ponto-t |
| | "Baixar a cópia" | 30 registro-t |
| | "Baixar PDF" | Excalidraw 2.7 |
| Enviar | "Enviar documento" | 07, 30, 40 doca; título de 10 escolher-t |
| | "Enviar o primeiro documento" | 30 vazia-c/t |
| | "Enviar um laudo" | 40 vazio-c |
| | "Enviar" | 10 previa-c/t |
| | "Escolher outro PDF" / "Enviar outro arquivo" | 10 recusa-c / recusa-t |
| | "+ Enviar documento" | Excalidraw 1.2 |
| Valores e exames | "Exames com mais de um ponto", "3 conferidos" | 07, 30 |
| | "Exames com mais de um valor", "3 valores conferidos" | 40 lista-c |
| | "Exames em curva" | 40 lista-t, vazio-t |
| | "16 valores entraram nas curvas" | 20 confirmado-c/t |
| | "os 14 valores entram nos exames de Benício" | 10 lido-c |
| | "Os valores conferidos entraram na curva de cada exame." | 30 registro-c/t |
| | "Ver os exames" / "Ver os exames deste laudo" | 20 confirmado / 30 registro |
| Contagem da cena | 17 lidos, 15 sem dúvida, 2 para conferir | 07 inicio-c, 07 conferir-c, 20 cena-c |
| | "O leitor deixou 2 valores em dúvida." (sem o 17 e o 15) | 30 cheia-c, familia-c |
| | 16 nas curvas, 1 de fora | 20 decidido-c/t, confirmado-c/t (bate com 15 + 1) |
| Páginas do laudo de 19/03/2024 | "Página 1 de 2", "PDF, 2 páginas, 412 KB", "Página 2 de 2" | 10 previa-c/t, lendo-c/t, demorando-c, falha-c |
| | "Página 1 de 1, 17 valores lidos" | 07 conferir-c, 20 todos |
| Laboratório | "Laboratório Quelvara" | títulos de 07, 30, 40 aguardando-c |
| | "Laboratório Quelvara de Análises Clínicas" | 40 eixo e tabela; o papel |
| | "Laudo Quelvara" | topo de 07 conferir-t e 20 -t |
| | "Lumeral Medicina Diagnóstica" / "Lumeral" | 30, 40 / 30 registro-t ("Hemograma, Lumeral") |
| Documento Lumeral de 12/08/2024 | "Hemograma, Lumeral Medicina Diagnóstica" | 07, 30 |
| | "Laudo de exames, Lumeral Medicina Diagnóstica" | 10 lido-c |
| Nomes de exame | "Glicose" / "Glicose de jejum" / "glicemia" / "GLICOSE - SORO" | 07, 30, 20 / 40 / 10 lido-c / papel |
| | "Eritrócitos" / "Hemácias (eritrócitos)" | 10 lido-c / 40 lista-c |
| | "TGO 29 UI/L" / "Aspartato aminotransferase (AST, TGO) 36 U/L" | 20 aberto-c / 40 lista-c |
| Autoria, a médica falando de si | "Enviado hoje por você, Dra. Iolanda Ferraz Quintal, verificado." | 07 e 30 cheia-c, 1º registro |
| | "Conferido por Dra. Iolanda Ferraz Quintal, verificado" | 07 e 30 cheia-c, 2º registro, mesma tela |
| | "Enviado e conferido por você, verificado" | 40 ponto-c |
| Autoria, a mãe falando de si | "Conferido por você." | 30 cheia-t |
| | "Enviado e conferido por você." | 30 familia-c |
| | "Conferido pela família." | 20 confirmado-t |
| Voltar | "Voltar à linha do tempo" / "Voltar" / "Voltar sem guardar" / "Cancelar" / "Ver na linha do tempo" | 10 e 20 -c, 60 sair-c / 30 registro-t / 50 / 60 criar-c, 40 baixar-c / 20 confirmado |
| Sair | "Sair" / "Sair deste celular" / "Sair neste computador?" | 60 criancas-c, uma-c, aguardando-c, recusado-c / 60 aguardando-t / 60 sair-c |
| Pedir o vínculo | "Enviar para o time conferir" / "Enviar para conferir" | 60 criar-c / criar-t |
| Entrar | "Pedir o link" | 60 entrar-c/t |
| | "Digita o e-mail e toca 'Entrar'" | Excalidraw 5.2 |
| Editar "Sobre a criança" | "Atualizar" / "Escrever" | 30 familia-c / 30 vazia-t |
| Data do cartão | "Informado pela família em 20/11/2026" / "Informado pela família" | 50 / 30 |
| Escola | "Escola Girassol" / "Escola Girassol de Exemplo" | constelação de 30 / 50 |
| Família | "A mãe, responsável" / "Você, responsável" / "A família, que enviou" / "Informado pela família" | 30 cheia-c / 30 familia-c / 40 tabela / cartão |
| Datas da cena | hoje = 27/11/2026, enviado às 14:32, coleta 19/03/2024, liberação 20/03/2024 | 10 lendo ("Laudo enviado hoje às 14:32"), 20 confirmado ("Hoje, 27/11/2026"), papel. Batem entre si |

---

## 5. A cena do vídeo, quadro a quadro

Pedido: uns 9 segundos, "laudo lido, valor errado barrado, pessoa corrige, confirma"; fala do João: "nenhum valor errado passou sem aviso: na dúvida, uma pessoa confirma".

### Computador (1440 x 900)

| Tempo | Quadro que existe | O que se vê | Problema |
|---|---|---|---|
| 0,0 a 1,5 s | 10 lendo-c | "Lendo o laudo", fio descendo, "Página 2 de 2 Lendo" | mostra a página 2 (vitaminas), não a do valor; e o laudo de 20 tem 1 página. FALTA um lendo-c de 1 página |
| 1,5 a 2,0 s | nenhum | a leitura termina e os itens descem pelo fio | FALTA o quadro de transição |
| 2,0 a 4,0 s | nenhum (cena-c já traz "5,1") | "Hemoglobina glicada (HbA1c)", "51 %" grande, "O leitor não tem certeza deste número. Confira no laudo.", campo vazio | FALTA o barrado com o campo vazio: é o momento que a fala descreve |
| 4,0 a 5,5 s | 20 cena-c, depois 20 guardado-c | digita "5,1", "Guardar"; a linha vira "Hemoglobina glicada: 5,1 %. O leitor tinha lido 51 %." | ok |
| 5,5 a 6,5 s | 20 guardado-c, depois 20 decidido-c | GAMA GT: "O leitor não reconheceu o nome deste exame", "Deixar de fora da curva" | ruído: um segundo tipo de dúvida que a fala não cobre; "Faltam 2 decisões" sugere dois erros |
| 6,5 a 7,5 s | 20 decidido-c | "Confirmar página" ligado | ok |
| 7,5 a 9,0 s | 20 confirmado-c | "Página confirmada", "16 valores entraram nas curvas ... 1 ficou de fora: GAMA GT" | "16 valores entraram nas curvas" é falso para 9 deles (achado 8). FALTA a curva com o 5,1 para fechar a ideia |

### Telefone (390 x 844)

| Tempo | Quadro | O que se vê | Problema |
|---|---|---|---|
| 0,0 a 1,5 s | 10 lendo-t | páginas pequenas no fio, "Página 2 de 2 Lendo" | mesma divergência de páginas |
| 1,5 a 4,0 s | nenhum | 20 cena-t com o campo vazio | FALTA; a faixa do laudo mostra a linha "HEMOGLOBINA GLICADA (HbA1c) 5,1 %" em letra minúscula |
| 4,0 a 5,5 s | nenhum | teclado numérico aberto enquanto digita "5,1" | FALTA: o teclado cobre a doca e talvez o campo; nenhum quadro de 20 desenha o teclado (50 observacao-t admite: "O teclado do telefone não está desenhado.") |
| 5,5 a 6,5 s | 20 guardado-t | GAMA GT abre sozinho, "Deixar de fora da curva" | ruído, como no computador |
| 6,5 a 7,5 s | 20 decidido-t | "Confirmar página" na doca | ok |
| 7,5 a 9,0 s | 20 confirmado-t | "Página confirmada", "16 valores entraram nas curvas" | mesma frase falsa |

O que atrapalha a leitura em 9 segundos:
- Texto demais na primeira tela: topo com 3 linhas, título "2 valores para conferir", subtítulo de 15 palavras, rótulos "O leitor leu" e "Referência impressa no laudo", aviso, rótulo do campo. Em 2 segundos o espectador lê o "51 %" e mais nada.
- A ligação entre o "51 %" da tela e o "5,1" do papel não aparece: a página do laudo tem letra de uns 9 px no computador e menor no telefone, e nada pode ser marcado no papel (D18). A fala tem de carregar isso, ou a edição do vídeo amplia o papel.
- O item GAMA GT tira 1 a 2 segundos e mostra outra coisa. Para o vídeo, a variante com um item só em dúvida (ou o GAMA GT já decidido) conta a história inteira.

Quadros que faltam para a cena: lendo de 1 página; leitura terminando; barrado com campo vazio (c e t); teclado aberto (t); a curva da hemoglobina glicada com o ponto 5,1 em 19/03/2024 (entra entre 17/10/2023 e 12/08/2024; o "Último valor" continua 5,4).

---

## 6. Achados

Gravidade: **B** bloqueia o fluxo, **I** importante, **M** menor.

| # | Grav. | Maquete e quadro | Problema (com o texto exato) | Correção sugerida |
|---|---|---|---|---|
| 1 | B | 10 escolher-t, previa-t, recusa-t, sem-leitura-t; 20 cena-t, guardado-t, decidido-t, pagina-inteira-t, sem-data-t; 07 conferir-t | Nenhuma volta no telefone. recusa-t só tem "Enviar outro arquivo"; quem desiste fica preso. A regra de `LEIA.md` ("em tela de tarefa a doca é da ação da tarefa") não deixa lugar para voltar | Doca como em 30 registro-t: "Voltar" à esquerda, ação principal à direita. Escrever a regra em `LEIA.md` |
| 2 | B | 07 inicio-c/t; 30 cheia-c/t, familia-c, filtro-c, pendente-c, muitas-c | O registro é `<article class="folha registro">` sem link nem botão. 30 registro-c/t e manual-c não têm entrada pela linha do tempo (registro-c só por 40 ponto-c, "'Ver o documento' leva ao registro na linha do tempo"). Excalidraw 4.5: "Toca num card para expandir o registro"; 1.12: "com link para a cópia limpa" | Card inteiro clicável, ou "Abrir" em cada registro, e a legenda de registro-c dizendo de onde se chega |
| 3 | B | 30 pendente-c; 20 familia-c | A médica vê o laudo da família sem botão e 20 familia-c não tem entrada. E 20 familia-c diz "Por enquanto, só a família vê este laudo" enquanto a médica está nele | Decidir com o Arthur: ou a linha não abre (e 20 familia-c sai) ou abre por "Ver situação" com texto coerente |
| 4 | B | 10 previa-c/t, lendo-c/t, demorando-c, falha-c contra 20 todos | O mesmo laudo (Quelvara, coleta 19/03/2024) tem "PDF, 2 páginas" e "Página 2 de 2" em 10 e "Página 1 de 1, 17 valores lidos" em 20. A página 2 (ferritina, ferro, B12, zinco, cálcio, hemoglobina 13,1) some, e nenhum quadro mostra a passagem para a página 2 depois de "Confirmar página" | Usar laudo de 1 página em 10, ou desenhar "Página 1 confirmada, falta a página 2" e a conferência da página 2 |
| 5 | B | 30, 40, 50, 10, 20 (todas as telas com criança); 60 sair-c | Sem "Sair" e sem "Trocar criança". Em 30 o nome é `<span>Dra. Iolanda Ferraz Quintal</span>`, texto puro. 60 sair-c volta com "Voltar à linha do tempo", de onde não se chega a ele. A escola, num computador compartilhado, fica logada 30 dias sem como sair. Excalidraw 11.1 e 11.6 pedem os dois | Nome de quem usa vira menu com "Trocar criança" e "Sair" nos dois topos; no telefone, item no topo ou na doca |
| 6 | B | 60 uma-c; 60 aguardando-c/t; 60 recusado-c | A mãe no telefone não tem a primeira tela (só uma-c, computador). Não há estado "vínculo aprovado", embora aguardando diga "A decisão aparece nesta tela"; recusado só existe no computador | Desenhar uma-t, aprovado-c/t e recusado-t, ou dizer na legenda que o aprovado abre 30 vazia |
| 7 | B | 30 essencial-c/t | "Ela pode enviar documento e abrir a página do que enviou", mas o back devolve 404 nas leituras para o essencial; quem envia confere; o laudo dela fica "Aguardando confirmação" sem saída. Nenhum quadro | Decidir (lacuna no back, ou essencial só registra à mão) e desenhar o caminho dela em 10 e 20 |
| 8 | I | 20 confirmado-c/t, decidido-c/t; 30 registro-c/t | "16 valores entraram nas curvas" e "Os valores conferidos entraram na curva de cada exame." contra 40 lista-c "Com um valor só: 10 exames, sem curva até chegar o segundo valor". Do laudo da cena, TGP, creatinina, ureia, sódio, potássio, insulina, prolactina, TSH e T4 livre não ganham curva | "16 valores entraram nos exames", como 10 lido-c já diz |
| 9 | I | 20 confirmado-c/t; 30 registro-c/t; 40 | Não existe a curva depois da confirmação (o 5,1 de 19/03/2024 nunca aparece). "Ver os exames" e "Ver os exames deste laudo" não têm destino desenhado | Quadro 40 com 4 pontos e definir o destino dos dois botões |
| 10 | I | 20 familia-c; 30 cheia-c; 40 curva-c | A decisão do Arthur (memória, 21/11): o laudo da família entra "enviado pela família, ainda sem conferência do médico, para o médico saber e conferir também". As maquetes dizem "Aqui você acompanha, sem decidir os valores"; depois de confirmado, o selo é o mesmo "Conferido"; na curva o ponto é igual | Levar a escolha ao Arthur (D17 contra D75 segue aberta) antes de aprovar 20 e 30 |
| 11 | I | 10 lido-c | Sem nenhuma dúvida, a médica ainda vê "Nenhum valor em dúvida. Confira com o papel ao lado e confirme a página." e clica "Confirmar página". Decisão do Arthur: "A conferência só aparece quando há valor incerto." | Mostrar ao Arthur que o back não confirma sozinho; propor confirmar na própria linha do tempo ou mudar o back |
| 12 | I | 20 pagina-inteira-c/t | Sem "Certo", cada um dos 17 valores pede digitação ("Glicose: 82 mg/dL. Igual ao que o leitor leu."). Excalidraw 1.10 tem "Certo". Para "pouco saco", 17 digitações | Pergunta 3 de `continuar-daqui.md` ao João e ao Kristen; na maquete, botão "Igual ao laudo" quando existir |
| 13 | I | 20 cena-c, guardado-c, aberto-c, decidido-c | A mesma decisão `nao_e_exame` se chama "Não é exame" no item 1 e "Deixar de fora da curva" no item 2. Corrigir tem três verbos: "Corrigir" (aberto-c), "Guardar" (cena), "Mudar" (decidido) | Um verbo por ação, combinado com o Arthur, e o mesmo do Excalidraw quando possível |
| 14 | I | 30 cheia-c; 40 lista-c; 40 escola-c; 50 | A navegação muda de lugar (esquerda no topo grande, direita no topo curto) e de ordem ("Escola  Linha do tempo" em 40 escola-c), e some em 50 | Mesmo lugar e mesma ordem em todos os topos do computador |
| 15 | I | 50 inicio-c (legenda); 40 escola-c; 50 sem-acesso-c | 50: "Sem navegação de seções" e topo grande. `LEIA.md`: "Em tela de seção (Exames, Escola), a navegação vai à direita". 40 escola-c tem navegação "Escola  Linha do tempo" e "Ir para a tela da escola"; 50 sem-acesso-c tem "Ver minhas crianças" | Decidir se a escola tem linha do tempo e alinhar os três |
| 16 | I | 30 filtro-c; 30 cheia-c | Ao filtrar, a estrela "Família" acende com a médica usando; `LEIA.md` diz "a estrela de quem usa acesa". Em cheia-c os rótulos são `<p class="cons-rot">`, sem cara de botão; só viram botão depois de filtrar. Telefone não filtra. Excalidraw 4.3 pede filtro por tipo ou por profissional | Filtro como controle próprio no alto da lista; estrela acesa só para quem usa |
| 17 | I | 30 muitas-c; 20 nome-c | "Não confirmado" ("Os valores ficaram fora das curvas.") aparece sem tela que leve a ele. 20 nome-c diz "Se for de outra criança, não confirme: ele fica aguardando", e o laudo fica para sempre com "Conferir 2 valores" | Ação "Este laudo não é do Benício" que leva a "Não confirmado", ou tirar o estado |
| 18 | I | 10 escolher-t; 40 vazio-c | O botão principal "Fotografar" não funciona hoje ("Até lá, só 'Escolher PDF' funciona"). 40 vazio-c promete "PDF ou foto do laudo, até 50 MB" | No MVP, "Escolher PDF" principal; "Fotografar" fora ou desligado com o motivo |
| 19 | I | 40 lista-c/t, vazio-t | Depois do primeiro laudo, todos os exames têm um valor só; não há quadro disso. E os "Com um valor só" não são link, então não abrem ponto, documento nem baixar | Quadro "primeiro laudo" e linhas de valor único tocáveis |
| 20 | I | 10 previa-c, lendo-c; tabela de textos | Não há quadro do arquivo subindo ("Enviando" do Excalidraw 1.4) nem de "sem internet" ("Sem internet, o app avisa e espera."); a tabela diz para "rede": "Confira a internet e tente de novo" | Quadros enviando-t e sem-rede-t, e decidir se espera ou pede de novo |
| 21 | I | 30 familia-c, vazia-t, registro-t; 20 familia-c | Funções sem tela: "Atualizar" e "Escrever" (Sobre a criança), "Baixar a linha do tempo em PDF", "Baixar a cópia / Pede o código do dia" no telefone, "se a família liberar o laudo para você" (Fluxo 10) | Desenhar ou tirar do MVP |
| 22 | I | 50 observacao-c/t | "A observação entra no histórico com o nome da escola", mas nenhum quadro de 30 mostra observação da escola para a família ou a médica (Excalidraw 3.8 em aberto) | Decidir com o Arthur quem vê e desenhar, ou mudar o texto |
| 23 | I | 60 criancas-c/t; 50 | Para a escola, a lista diz "Escolha uma para abrir a linha do tempo" e "Abrir a linha do tempo", mas o destino é a tela da escola; e 50 não volta à lista | Rótulo por perfil ("Abrir") e volta à lista em 50 |
| 24 | I | 07 inicio-c contra 30 cheia-c | O 07, aprovado como modelo, diz "O leitor leu 17 valores: 15 sem dúvida e 2 para conferir."; 30 diz "O leitor deixou 2 valores em dúvida." | Mostrar ao Arthur a troca e o motivo (o item só traz `itensAConferir`) |
| 25 | I | 30 cheia-c, cheia-t, familia-c; 20 confirmado-t; 40 ponto-c | A mesma pessoa em formas diferentes: "Enviado hoje por você, Dra. Iolanda" e "Conferido por Dra. Iolanda" na mesma tela; a mãe é "Conferido por você.", "Enviado e conferido por você." e "Conferido pela família." | Regra única: quem olha é sempre "você" |
| 26 | I | 20 familia-c; 30 muitas-c | "Aguardando confirmação" e "Aguardando a família conferir" no mesmo quadro; finais "Conferido" e "Não confirmado" com verbos diferentes | "Aguardando confirmação" sempre; finais com o mesmo verbo |
| 27 | I | 40 | O bloqueio do Excalidraw 2.6 ("disponível só pra quem enviou, ou após liberação da família") não tem quadro: a médica tocando o ponto de 17/10/2023, que a família enviou | Quadro ponto-familia-c |
| 28 | I | 07 inicio-c/t; 30 cheia-c/t, familia-c | Dois botões principais: "Enviar documento" e "Conferir 2 valores" (`LEIA.md`: "Um principal por tela"). 30 vazia-c já tira "Enviar documento" do topo para respeitar a regra | "Enviar documento" como contorno no topo quando houver conferência pendente |
| 29 | I | 20 cena-c/t | Para o vídeo falta o barrado com o campo vazio (cena-c já traz "5,1") e, no telefone, o teclado aberto | Quadros barrado-c/t e teclado-t |
| 30 | I | 20 cena-c, guardado-c | Na cena, GAMA GT é outro tipo de dúvida, custa um clique e 1 a 2 s, e "Faltam 2 decisões" sugere dois erros | Variante da cena com um item só em dúvida |
| 31 | I | 30 essencial-c/t | "Ver o documento" não tem quadro: 30 manual-c é a visão da médica, sem página | Quadro do documento aberto para quem enviou |
| 32 | M | 10 lido-c; 20 aberto-c; 40 lista-c | "Glicose", "Glicose de jejum", "glicemia"; "Eritrócitos" e "Hemácias (eritrócitos)"; "TGO 29 UI/L" e "Aspartato aminotransferase (AST, TGO) 36 U/L" | Um nome e uma unidade por exame, vindos do catálogo |
| 33 | M | 07, 30, 40, 20 -t | "Laboratório Quelvara", "Laboratório Quelvara de Análises Clínicas", "Laudo Quelvara"; "Lumeral" e "Lumeral Medicina Diagnóstica" | Nome curto em título, longo só em tabela, com regra escrita |
| 34 | M | 30 contra 10 lido-c | O mesmo documento é "Hemograma, Lumeral Medicina Diagnóstica" e "Laudo de exames, Lumeral Medicina Diagnóstica"; e traz glicose e colesterol, não só hemograma | "Laudo de exames" em todos, já que o back não dá título |
| 35 | M | 07, 30, 40, 10 | Enviar tem seis rótulos: "Enviar documento", "Enviar o primeiro documento", "Enviar um laudo", "Enviar", "Escolher outro PDF", "Enviar outro arquivo" | "Enviar documento" na entrada, "Enviar" na prévia |
| 36 | M | 07, 30; 40 | "Exames com mais de um ponto" e "3 conferidos" contra "Exames com mais de um valor", "3 valores conferidos" e "Exames em curva" | Um só |
| 37 | M | 30, 40 | Ver: "Ver o laudo" e "Ver o documento". Baixar: "Baixar o laudo", "Baixar", "Baixar a cópia" | Um verbo e um objeto cada |
| 38 | M | 30 registro-t, 50, 60 | Voltar: "Voltar à linha do tempo", "Voltar", "Voltar sem guardar", "Cancelar". Sair: "Sair", "Sair deste celular". criar-t sem "Cancelar"; criancas-t sem "Sair"; aguardando-t sem "Criar o histórico de outra criança" | Mesmo rótulo e as mesmas saídas nos dois aparelhos |
| 39 | M | 50; Excalidraw | Tela diz "Aviso"; Excalidraw, códigos de quadro e PRODUCT.md dizem "alerta". "Guardar observação" contra "Salvar" | Escolher um e corrigir os outros lugares |
| 40 | M | 50 inicio-c | "Aviso de profissional de saúde, 24/11 às 18h20" sem nome nem conselho (Excalidraw Fluxo 9: "profissional + conselho") | Provisório declarado; manter na lista da rota de pessoas |
| 41 | M | 50 contra 30 | "Informado pela família em 20/11/2026" na escola; sem data na linha do tempo | Data nos dois |
| 42 | M | 60 entrar-c/t | "Pedir o link" e celular obrigatório contra "Digita o e-mail e toca 'Entrar'." | Já está nas decisões em aberto; mostrar ao Arthur |
| 43 | M | 60 enviado-c/t | "Cada e-mail recebe no máximo 5 links por minuto." contra `contrato/rotas.ts`: "5 por minuto por endereço, somados" (endereço de rede, somando todos os pedidos de login) | Conferir no back e reescrever |
| 44 | M | 60 | Não há link-c: a médica abre o link no computador | Quadro link-c |
| 45 | M | 60 aguardando-c/t | "Histórico criado" antes da aprovação; o Excalidraw diz "Vínculo aprovado: histórico criado" e "aguardando conferência" | "Pedido enviado" até a aprovação |
| 46 | M | 40 curva-t | "Referência impressa no laudo: 4,0 - 5,6" sem dizer de qual laudo (no computador: "no laudo de 12/08/2024") | Dizer a data |
| 47 | M | 50 inicio-c, ciente-c | O estado "Ciente" vem na cor de link, igual ao rótulo do botão "Ciente" | Estado em tinta comum, com o verbo no passado |
| 48 | M | 30 cheia-t, vazia-t | Topo grande sem "quem usa" (`LEIA.md`: o topo grande traz "quem usa") | Rótulo "Você" sob a estrela acesa |
| 49 | M | 20 erro-c | GAMA GT já decidido e o item 1 falhando, ordem oposta à de guardado-c | Item 2 ainda aberto no erro |
| 50 | M | 07 e 30 cheia-c, familia-c | A miniatura (`img.mini`) leva à linha do tempo o papel com os valores impressos; o cabeçalho de 30 diz que a lista "nunca traz valor de exame" | Confirmar com o Arthur se a miniatura fica |
| 51 | M | 20 cena-c contra guardado-c | GAMA GT aparece sem referência e com valor pequeno em cena-c, e com "12 UI/L" grande e "5 a 25 UI/L" em guardado-c | Mesmo desenho nos dois |
| 52 | M | 60 sair-c | Um passo a mais de confirmação ("Sair neste computador?") que o Excalidraw não pede ("Toca 'Sair' pra derrubar a sessão") | Sair direto, com o aviso na tela de entrar |
| 53 | M | 40 baixar-c | "código do dia" que "vale por 10 minutos" | Explicar: o código vale 10 minutos e libera o dia |
| 54 | M | 60 uma-c | Quem entra sem criança vê "Criar o histórico"; um profissional antes do convite veria o mesmo | Texto que sirva a quem espera convite |
| 55 | M | 30 essencial-c | "não verificado" sem explicação para a própria Taíssa | Uma linha dizendo o que é e quem confere |
| 56 | M | 10 lendo-c (legenda) | "página 1 'pronta'" (código do back) na legenda; não aparece na tela | Nenhuma, só atenção ao copiar textos |

Regras do pedido, conferidas:
- Mais de um botão principal: achado 28. Nas telas de conferência o segundo principal ("Confirmar página") está desligado, o que é aceitável.
- Estrela fora do céu, da constelação e do selo: nenhuma; mas o filtro muda o sentido da estrela acesa (achado 16).
- Valor de exame na linha do tempo ou na escola: nenhum valor em texto; só a miniatura do papel (achado 50).
- Interpretação de valor: nenhuma. "Desejável: Inferior a 170 mg/dL" é texto copiado do laudo.
- "Só dado fictício": presente em todos os 93 quadros.
- "pronto", "garantido", "100%": nenhum na tela; "pronta" só na legenda e na tabela de textos de 10.
- Travessão: `python -I web/maquetes/conferir-texto.py` nos sete arquivos e em `LEIA.md` respondeu "sem travessão".
