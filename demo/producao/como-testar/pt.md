# Como testar a demonstração do Sanduleak

Roteiro para pessoas e para agentes automáticos com navegador. Todos os dados são fictícios.
Cada passo abaixo foi feito de verdade num Chrome sem janela, com duas abas: uma na página do acesso e outra no app.

## Entrar sem cadastro (o caminho mais curto)

Cada endereço abaixo cria um acesso de demonstração e abre o aplicativo já dentro da conta, sem link, sem código e sem senha:

- Mãe: `https://demo.sanduleak.org/demo/entrar/mae`
- Profissional de saúde: `https://demo.sanduleak.org/demo/entrar/profissional`
- Escola: `https://demo.sanduleak.org/demo/entrar/escola`

1. Abra um dos endereços e espere até 30 segundos. A resposta é um redirecionamento para `https://demo.sanduleak.org/` já com a sessão; o aplicativo leva sozinho para a criança.
2. Deu certo quando o título da aba é "Aurora: Linha do tempo | Sanduleak" (mãe e profissional) ou "Página da escola | Sanduleak" (escola). O alto da tela mostra o nome da conta, por exemplo "Profissional da demonstração" ou "Escola da demonstração".
3. Continue pela Parte 3 (mãe), pela Parte 4 (profissional) ou pela Parte 5 (escola), a partir do passo 1 de cada uma.

Para agente automático: é um pedido GET que responde 303 com o cookie da sessão. Siga o redirecionamento guardando cookies e com JavaScript ligado. Sem JavaScript, confirme a entrada com um GET em `https://demo.sanduleak.org/api/v1/me` enviando o cookie da sessão: a resposta 200 traz `tipoDeConta` e `nome`. Abra cada endereço uma vez só: cada abertura gasta um acesso, e há um limite por hora para cada endereço de internet. Entrar por outro papel troca a sessão daquele navegador; para dois papéis ao mesmo tempo, use perfis ou contextos separados. Os laudos de exemplo para o envio ficam em `https://demo.sanduleak.org/demo/`. Se a página disser que não há acesso disponível, espere um minuto e abra de novo.

O guia para pessoas, com as perguntas de opinião, fica em `https://demo.sanduleak.org/demo/guia/`. O caminho com link e código, descrito a seguir, continua valendo e mostra a entrada como ela é no produto.

## Resumo em seis linhas

1. Abra `https://demo.sanduleak.org/demo/` e clique em "Começar".
2. Guarde o endereço da página que abrir (`https://demo.sanduleak.org/demo/a/<token>`). Ela mostra três contas (Mãe, Profissional, Escola), cada uma com E-mail e Celular.
3. Abra `https://demo.sanduleak.org/` em outra aba, preencha "E-mail" e "Celular, com DDD" de uma conta e clique em "Pedir o link".
4. Volte à página do acesso, pegue o endereço do link "Abrir o link que chegou" e abra esse endereço na aba do app. Clique em "Entrar".
5. Se o app pedir "Código", pegue os 6 números do aviso "SMS para ..." na página do acesso, digite e clique em "Entrar".
6. Você está dentro quando o endereço vira `https://demo.sanduleak.org/c/<id da criança>`.

## Regras para agente automático (leia antes)

- **Peça um acesso só.** Há um limite de acessos por hora para cada endereço de internet. Se aparecer "Muitos acessos pedidos daqui", use o acesso que você já tem.
- **Não há senha.** A entrada tem três etapas: pedir o link, abrir o link e clicar em "Entrar", digitar o código de 6 números.
- **Use duas abas no mesmo navegador**: aba A na página do acesso, aba B no app. A entrada fica com o navegador que clica em "Entrar".
- **Não espere a página do acesso atualizar sozinha.** Ela busca os avisos a cada 5 segundos, mas numa aba em segundo plano o navegador atrasa esse relógio (medido: 21 segundos para um link, e um código que não apareceu em 30 segundos). Contorno que funciona: recarregue a página do acesso, ou leia `GET https://demo.sanduleak.org/demo/a/<token>/codigos`, que responde em JSON na hora (medido: menos de 2 segundos depois do pedido).
- **Pegue o aviso da conta certa.** A lista de avisos guarda os antigos, com o mais novo primeiro. O link certo está no aviso "E-mail para <e-mail da conta>". O código certo está no aviso "SMS para <celular da conta>". Não pegue "o primeiro código da página" sem conferir o celular: código de outra conta gasta uma das 5 tentativas e mostra "Este código não confere ou já venceu."
- **Os links da página do acesso abrem em aba nova** (`target="_blank"`). Em vez de clicar, leia o `href` e navegue para ele na aba certa.
- **Os campos do app não têm `name`, e o `id` muda a cada carga.** Use o rótulo ou estes seletores: `input[type=email]`, `input[type=tel]`, `input[autocomplete="one-time-code"]`, `input[type=file]`.
- **O app é uma página só, com rotas no navegador.** Depois de cada clique, espere o texto ou o título indicado, não um carregamento de página.
- **Envio de arquivo:** os botões visíveis abrem a janela de arquivos do sistema. Para agente, coloque o arquivo direto no `input[type=file]` (campo escondido).

Formato do JSON de avisos (`/demo/a/<token>/codigos`):

```
{"mensagens": [{"canal": "sms" ou "email", "contato": "<celular ou e-mail>", "quando": <segundos>, "link": "<endereço ou vazio>", "codigo": "<6 números ou vazio>"}]}
```

A ordem é do mais novo para o mais antigo.

## Parte 1: pegar o acesso

1. Abra `https://demo.sanduleak.org/demo/`. Título da aba: "Demonstração do Sanduleak". Título na tela: "Experimente o Sanduleak".
2. Clique no botão "Começar" (único `button[type=submit]` da página).
3. Espere até 5 segundos (medido: menos de 1). Deu certo quando o endereço é `https://demo.sanduleak.org/demo/a/<token>` (token de 32 caracteres), o título da aba é "Seu acesso à demonstração" e o título na tela é "Seu acesso".
4. Guarde esse endereço. Ele é o seu acesso.
5. Leia as três contas, nos blocos "Mãe", "Profissional" e "Escola" (`section.contas article`). Em cada bloco, "E-mail" e "Celular" estão em `<code>`. Copie o celular como está, com `+55` na frente.
6. Na mesma página ficam os "Laudos para enviar" (quatro links para PDF, `crianca01_laudo03.pdf` a `crianca01_laudo06.pdf`) e a seção "Link de entrada e códigos" (`#avisos`), que começa com "Nenhum aviso ainda."

Se em vez disso aparecer "Estamos preparando novos acessos", espere cerca de um minuto e clique em "Tentar de novo" (este caso não aconteceu no teste; está no código do painel).

## Parte 2: entrar no app (igual para os três papéis)

1. Abra `https://demo.sanduleak.org/` na aba B. É o destino do link "Abrir o app". O app leva para `https://demo.sanduleak.org/entrar`.
2. Espere o campo "E-mail" aparecer. Na primeira carga a tela mostra "Abrindo" e "Buscando suas crianças" por até 5 segundos; espere até 10. Deu certo quando o título da aba é "Entrar | Sanduleak" e a tela mostra "Entrar no Sanduleak".
3. No campo "E-mail" (`input[type=email]`), escreva o e-mail da conta.
4. No campo "Celular, com DDD" (`input[type=tel]`), escreva o celular da conta.
5. Clique em "Pedir o link". Em 1 a 2 segundos o título da aba vira "Link pedido | Sanduleak" e a tela mostra "Abra o link no seu e-mail". O endereço continua `/entrar`.
6. Na aba A, recarregue a página do acesso. Na seção "Link de entrada e códigos", ache o aviso "E-mail para <e-mail da conta>, às HH:MM:SS". Dentro dele há o link "Abrir o link que chegou". Leia o `href`: tem a forma `https://demo.sanduleak.org/entrar#t=<token>`.
7. Na aba B, navegue para esse endereço. O endereço vira `/entrar/link`, o título da aba vira "Abrir o link de entrada | Sanduleak" e a tela mostra "Entrar neste computador".
8. Clique no botão "Entrar".
9. Se a tela mostrar "Digite o código do SMS" (título da aba "Código do SMS | Sanduleak"), o navegador é novo para essa conta. Na aba A, recarregue a página do acesso e ache o aviso "SMS para <celular da conta>, às HH:MM:SS". Os 6 números estão logo abaixo (`.aviso .codigo`).
10. Na aba B, escreva os 6 números no campo "Código" (`input[autocomplete="one-time-code"]`, texto de exemplo "000000") e clique em "Entrar" (`button[type=submit]`).
11. Espere até 15 segundos (medido: de 1 a 6). A tela passa por "Abrindo". Deu certo quando o endereço não começa mais com `/entrar`.

Prazos: o link vale 15 minutos e serve uma vez. O código vence junto com o link e aceita 5 tentativas. Se algo vencer, clique em "Pedir outro link" e refaça a partir do passo 3.

Para trocar de conta no mesmo navegador: clique no link "Sair" (no alto), espere a tela "Sair neste computador?" (endereço `/sair`) e clique no botão "Sair". Em até 5 segundos o app volta para `/entrar`. Depois refaça a Parte 2 com a outra conta. Cada conta pede o código na primeira entrada.

## Parte 3: mãe

Entre com o e-mail e o celular do bloco "Mãe".

1. **Linha do tempo.** Depois da entrada, o endereço é `https://demo.sanduleak.org/c/<id da criança>` e o título da aba é "Aurora: Linha do tempo | Sanduleak". A tela mostra o nome "Aurora Fontarel Ourivel", "Linha do tempo", "2 registros, do último que entrou ao primeiro", dois itens "Laudo de exames, ..." com a marca "Conferido" e o cartão "Sobre a criança".
2. **Exames.** Clique no link "Exames" (no alto). Endereço: `/c/<id da criança>/exames`. Título da aba: "Aurora: Exames | Sanduleak". Espere até 5 segundos. Deu certo quando aparece "Exames com mais de um valor" e a lista (no teste, "14 exames", cada um com "2 valores", e mais "Com um valor só").
3. **Gráfico.** Clique no nome de um exame, por exemplo "Colesterol HDL" (endereço `/c/<id da criança>/exames/colesterol_hdl`). A tela mostra "Buscando o gráfico" por 2 a 5 segundos; espere até 10. Deu certo quando aparecem "Referência impressa em cada laudo", o gráfico e "Os 2 valores, em tabela". Para voltar: "Voltar para todos os exames".
4. **Baixar um laudo de exemplo.** Na página do acesso, seção "Laudos para enviar", baixe um dos PDFs, por exemplo `https://demo.sanduleak.org/demo/laudos/crianca01_laudo03.pdf` (cerca de 40 KB). Envie só esses laudos: pelo código da demonstração, qualquer outro PDF é recusado (isso não foi testado).
5. **Abrir o envio.** Clique em "Linha do tempo" e depois em "Enviar documento". Endereço: `/c/<id da criança>/enviar`. Título da aba: "Aurora: Enviar documento | Sanduleak". A tela mostra "Escolha o documento em PDF" e os botões "Escolher PDF" e "Solte o PDF aqui ou clique para escolher no computador".
6. **Escolher o arquivo.** Pessoa: clique em "Escolher PDF" e escolha o laudo baixado. Agente: coloque o arquivo no `input[type=file]` (aceita `application/pdf,.pdf`). Deu certo quando aparecem "Confira antes de enviar", o nome do arquivo e "PDF, 1 página, 40 KB".
7. **Enviar.** Clique no botão "Enviar". Espere sem clicar de novo: no teste foram 17 segundos até o endereço virar `/c/<id da criança>/laudo/<id do documento>` e 19 até a leitura aparecer. Espere até 3 minutos. Deu certo quando o título da aba é "Aurora: Conferir laudo | Sanduleak" e a tela mostra "4 valores para conferir" e "O leitor leu 24 valores."
8. **Conferir os itens em dúvida.** A tela mostra um item por vez ("1 de 4, o leitor leu ...") e, abaixo, "Faltam 4 decisões". Nesse laudo, os quatro itens têm o botão "Guardar sem gráfico". Clique nele e espere 1 a 2 segundos; o próximo item abre sozinho. Repita até "Faltam ..." sumir e aparecer "4 valores decididos".
9. **Confirmar.** Clique em "Confirmar laudo". Espere até 20 segundos (medido: 9). Deu certo quando o título da aba é "Aurora: Laudo | Sanduleak" e a tela mostra "Laudo conferido", "20 valores conferidos estão em Exames." e o link "Ver em Exames".
10. **Ver a curva com o ponto novo.** Clique em "Ver em Exames" e abra "Hemoglobina" (endereço `/c/<id da criança>/exames/hemoglobina`). Deu certo quando a tela mostra "3 valores" e "Os 3 valores, em tabela" (antes do envio eram 2).

O que a mãe vê no fim: o laudo enviado como "Laudo conferido" e o gráfico de cada exame desse laudo com um ponto a mais. A linha do tempo passa a ter 3 registros (visto depois, pela conta da profissional).

## Parte 4: profissional

Entre com o e-mail e o celular do bloco "Profissional".

1. Depois da entrada, o endereço é `https://demo.sanduleak.org/c/<id da criança>` e o título da aba é "Aurora: Linha do tempo | Sanduleak".
2. Deu certo quando o alto da tela mostra "Profissional da demonstração" e os links "Linha do tempo", "Exames", "Sair" e "Enviar documento".
3. A tela mostra a "Linha do tempo" (os laudos do histórico aparecem como "Enviado por você"; o que a mãe enviou aparece como "Enviado pela família"), o cartão "Sobre a criança" e uma lista "Exames" com o link "Ver os 24 exames".
4. "Exames" e o gráfico funcionam como na Parte 3, passos 2 e 3. A profissional vê a curva com o ponto que a mãe conferiu.

## Parte 5: escola

Entre com o e-mail e o celular do bloco "Escola".

1. Depois da entrada, o endereço é `https://demo.sanduleak.org/c/<id da criança>/escola` e o título da aba é "Página da escola | Sanduleak".
2. Deu certo quando o alto da tela mostra "Escola da demonstração" e só o link "Sair" (não há "Exames" nem "Enviar documento").
3. A tela mostra o "Aviso de profissional" com o botão "Marcar ciente", o cartão "Sobre a criança" e "As observações que você escreveu", com o link "Nova observação".
4. A escola não vê exames. Abrir `https://demo.sanduleak.org/c/<id da criança>/exames` com a conta da escola mostra "Não encontramos esta página" e o link "Ir para as crianças".

## O que trava um agente automático, e o contorno

| Trava | O que acontece | Contorno que funcionou |
|---|---|---|
| Troca de aba | "Abrir o app" e "Abrir o link que chegou" abrem aba nova. | Ler o `href` e navegar: o app na aba B, o link de entrada também na aba B. |
| Avisos atrasados | A página do acesso, em segundo plano, demora a atualizar (21 s para um link; um código não apareceu em 30 s). | Recarregar a página do acesso ou ler `/demo/a/<token>/codigos`. Assim o aviso aparece em menos de 2 s. |
| Código antigo na lista | Na segunda conta, o primeiro código visível ainda era o da conta anterior. Digitá-lo dá "Este código não confere ou já venceu." e gasta 1 de 5 tentativas. | Usar só o aviso "SMS para <celular da conta>" e o link do aviso "E-mail para <e-mail da conta>". |
| Campos sem nome | Sem `name`; `id` muda a cada carga. | Rótulos "E-mail", "Celular, com DDD", "Código", ou os seletores por tipo. |
| Dois botões "Entrar" | Um na tela do link (`type=button`), outro na tela do código (`type=submit`). "Sair" também existe como link (alto da tela) e como botão (tela `/sair`). | Conferir o título da aba antes de clicar. |
| Esperas sem barra de progresso | "Abrindo", "Buscando suas crianças", "Buscando o gráfico", "Buscando a página". Depois de "Enviar", 17 a 19 s sem mudança de endereço. Depois de "Confirmar laudo", 9 s. | Esperar pelo texto ou título de sucesso de cada passo, com os limites acima. Não clicar duas vezes. |
| Envio de arquivo | Os botões visíveis abrem a janela de arquivos do sistema; o campo de arquivo é escondido, sem `id` nem `name`. | Colocar o arquivo direto em `input[type=file]`. Agente sem acesso a arquivos deve pular os passos 4 a 10 da Parte 3; exames e gráfico já funcionam com o histórico que vem no acesso. |
| Avisos sem link nem código | A lista traz dois avisos antigos de e-mail (mãe e escola) sem link e sem código. | Ignorar. |

Colar texto funciona nos três campos (o teste inseriu o texto de uma vez, sem digitar tecla a tecla). Não há botão sem texto no caminho.

O que não foi conferido: o caminho com uma aba só. O link de entrada leva o token no próprio endereço, então deve funcionar sair do app para ler o link. Já a tela do código não guarda estado no endereço: se o agente sair dela para ler o código, pode ter de pedir outro link. Com uma aba só, leia o código pelo endereço `/demo/a/<token>/codigos` sem sair da tela, ou use duas abas.
