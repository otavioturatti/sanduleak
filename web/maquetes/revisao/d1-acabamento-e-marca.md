# Revisão D1: acabamento visual e expressão da marca

Maquetes do sistema "O fio", branch `arthur`, 28/11/2026. Revisão só de leitura; nada foi alterado no repositório.

**O que foi visto.** Folhas de contato de 10, 20, 30, 40, 50 e 60 (computador e telefone), a folha `00-sistema.html` capturada de novo inteira, e 41 quadros em tamanho real: 07 (inicio-c, conferir-c, inicio-t, conferir-t), 10 (escolher-c, previa-c, lendo-c, sem-leitura-c, escolher-t, lendo-t), 20 (cena-c, cena-t, confirmado-c, confirmado-t, decidido-c, familia-c), 30 (cheia-c, cheia-t, muitas-c, registro-c, registro-t, vazia-c, erro-c), 40 (curva-c, curva-t, lista-c, lista-t, ponto-c, ponto-t, aguardando-c), 50 (inicio-c, inicio-t, alerta-c, observacao-c), 60 (entrar-c, entrar-t, criancas-c, criancas-t, aguardando-c, criar-c). Também `fio.css`, `fio.js`, `ideias/base.css`, `geradores/40-exames.css`, o manual de marca e o CSS do site (`origin/turatti:site/index.html`).

---

## Veredito

1. Onde o fio comanda (linha do tempo, conferência, curva do exame, entrar), o conjunto já tem uma cara que só esta marca teria: pipa, céu, datas em Redonda e uma linha que liga a criança ao papel não existem em nenhum painel genérico.
2. Onde o fio vira margem (lista de exames, detalhe do registro, escolher arquivo, casa da escola, tela vazia), o painel volta: caixas brancas iguais, rótulo cinza em cima de valor, selos que repetem a linha de baixo, trio de colunas e o verde só nos botões.
3. O que falta não é enfeite: é disciplina de sistema (um ponto aceso por tela, uma barra de papel, uma escala de letra de nove passos, um jeito de voltar) e um único momento autoral, o de confirmar a página.

---

## Respostas às oito perguntas, em resumo

### 1. Um produto só, ou painel com topo escuro?

Um produto só no esqueleto: topo escuro com céu, pipa, fio, campo Névoa e folhas brancas aparecem em todo arquivo, e o 60 (tudo no céu) é o mais próprio de todos. O risco de "painel com topo escuro" está concentrado em seis quadros:

- **40 lista-c:** quatro cartões brancos iguais com o fio passando na margem, mais uma tabela em caixa.
- **30 registro-c:** grade "rótulo cinza / valor" (Laboratório, Data da coleta, Liberação do laudo) e metade direita vazia.
- **10 escolher-c:** zona de soltar arquivo tracejada ocupando a coluna inteira e o trio "Tipo / Tamanho / Páginas" com número grande.
- **30 vazia-c:** trio de colunas com título em negrito e duas linhas cada (o padrão mais "IA" do conjunto).
- **20 decidido-c:** três barras brancas idênticas.
- **30 cheia-c, do segundo registro para baixo:** barras iguais, cada uma com dois selos na ponta direita.

O que ainda tem cara de IA:

- **O selo "✦ Aguardando confirmação" com o brilho em ciclo.** A estrela de quatro pontas com uma faixa de luz passando é, entre 2024 e 2026, o ícone universal de "função de IA" (Gemini, Copilot, Notion). Num rótulo que diz que o sistema espera *uma pessoa*, isso pode ser lido como "a IA está trabalhando". A estrela foi pedido do Arthur e fica, mas o brilho em ciclo precisa parar (A12).
- Trios de colunas e números "de estatística" com rótulo cinza em cima.
- Selos que repetem a meta.
- 23 tamanhos de letra diferentes (de 13 a 58 px) nos seis arquivos: tudo parece ter o mesmo peso porque os passos são pequenos demais.

### 2. O fio, arquivo por arquivo

| Arquivo | Espinha ou enfeite | Onde perde o sentido | Onde poderia fazer mais |
|---|---|---|---|
| 07 e 30 | Espinha de verdade. A curva que sai da pipa no topo grande é o melhor desenho do conjunto. | Em 30 vazia-c e erro-c o fio acaba bem; em muitas-c, idem. | Varal de documentos (C2). |
| 20 | Espinha: desce da pipa no vão entre o papel e as decisões. É a ideia certa. | Dois anéis acesos (item e "Confirmar página" desligado); item decidido perde o ponto, então o progresso some do fio. | Marcar o progresso (B7) e o momento de confirmar (C1). |
| 10 | Espinha, mas picotada: passos a 38 px com vão de 11 px viram tracejado. | No telefone, 400 px de fio descendo por um campo vazio até a doca. | "Lendo" como fio sendo fiado (C6). |
| 40 curva | A melhor ideia do sistema: a curva é o próprio fio. | O trecho horizontal na altura do primeiro valor, antes da primeira data, lê como dado que não existe (A1). | Dar presença à curva (B13). |
| 40 lista | Enfeite na margem: um ponto por cartão, e os pontos não se ligam a nada. | Todo o quadro. | Virar o eixo do tempo (C4) ou acabar no título (B15). |
| 50 | Espinha que liga blocos de natureza diferente; as observações saem do fio para uma grade à direita. | "Observações da escola". | Mesma gramática do 30, com data à esquerda (B22). |
| 60 | Espinha em forma de passos, no escuro, com ponto vazado para o que vem depois. Muito bom. | Nada grave. | Constelação que acende com o acesso (C5). |

### 3. Hierarquia, composição e espaço vazio

Comentado tela a tela na seção 7. A regra geral para os vazios: **encher com conteúdo que já existe e que prova alguma coisa, nunca com ilustração.**

| Vazio | O que pôr |
|---|---|
| Lado direito do registro (30 registro-c) | A lista de valores daquele laudo, cada um levando à sua curva (B12). |
| Lado direito da nova observação (50 observacao-c) | "Sobre a criança" para ler enquanto escreve (B23). |
| Metade esquerda quando não há papel (10 escolher-c, 20 familia-c) | A silhueta de uma folha A4, no lugar do retângulo tracejado de coluna inteira (B9). |
| Metade direita do céu (60) | A constelação com função, mostrando quem já está ligado (B20, C5). |
| Erro e vazio (30 erro-c e vazia-c) | Nada: o fio terminando em ponto vazado já diz o que precisa. |

### 4. Tipografia

- **Redonda com caráter:** as datas penduradas no fio ("27 nov" a 24 px com o ano embaixo), os anos 2023 e 2022 em muitas-c, o "51 %" a 52 px e os nomes das crianças sob as pipas em 60 criancas-c.
- **Redonda só como "fonte de título":** os títulos de seção, todos entre 28 e 30 px ("Linha do tempo", "Sobre a criança", "Observações da escola", "Exames com mais de um valor"), iguais em todo lugar.
- **Escala tímida e confusa:** 13, 14, 15, 16 e 17 px convivem como texto de apoio, e de 20 a 36 px há nove tamanhos de título. A proposta de nove passos está em B2.
- **Texto pequeno:** o de 14 px está no limite e serve para metadado. O de 13 px está demais no telefone (rótulos da constelação, contador, linhas de apoio) e deveria ficar só em selo e no ano embaixo da data. O aviso "Só dado fictício" tem 12 px e é a menor letra do sistema, num aviso que é obrigatório (B28).
- **Linhas longas:** a nota de escala do 40 tem cerca de 160 caracteres por linha (A13).
- **Números:** os algarismos de mesma largura estão bem aplicados. Duas exceções: o zero à esquerda nas datas do fio ("05 set", B27) e o valor decidido sem o eco do número grande (B8).
- **Quebras:** sem `text-wrap: balance`, os títulos do telefone terminam com uma palavra sozinha (A10).

### 5. Cor

| Campo | Contraste com folha branca | Petróleo forte sobre ele | tinta-2 sobre ele | Leitura |
|---|---|---|---|---|
| Névoa `#E5EBEB` (em uso) | 1,21 | 4,31 | 6,22 | A folha branca se separa bem. Mas a luminância é a mesma do cinza 200 de qualquer biblioteca de painel (`#E9ECEF`, 1,19), e o matiz é ciano puro (180°): é ele que puxa a cara de "admin". |
| Papel `#F3F9F7` | 1,07 | 4,88 | 7,03 | Bonito no site, onde os campos de cor fazem o trabalho. No app, a folha desaparece e tudo vira linha fina sobre branco, que é o que o Arthur recusou duas vezes. |
| Petróleo claro `#E3F2EF` | 1,15 | 4,51 | 6,50 | É a marca, mas em tela cheia esverdeia a pele do papel; o Arthur já disse que não. |
| Areia `#EFEDE7` | 1,17 | 4,44 | 6,40 | Quente e simpático à noite, mas está fora da paleta fechada. Não entra. |

**Escolha: Névoa**, pelos dois usos.

- A médica, de dia e com luz forte no consultório, precisa que a folha branca se destaque do fundo. A Névoa é o único campo com 1,2 para 1 contra o branco sem cair no verde.
- A mãe, à noite no telefone, ganha com um campo um pouco mais escuro que o Papel, que ofusca menos.

Ajuste que proponho testar como quinta opção na `00-sistema.html`: **Névoa Petróleo `#E2ECEA`**. Tem exatamente os mesmos contrastes da Névoa (1,21, 4,31, 6,22), mas matiz de 168°, o mesmo da família Petróleo, e um pouco mais de cor. Deixa de ser "cinza de painel" sem virar o verde que incomodou. Os vizinhos acompanham: `--campo-2` `#D3DFDC` e `--linha-campo` `#BFCFCB` (B3).

**Distribuição do Petróleo.** Hoje ele está no botão, no fio (Petróleo forte), no anel aceso, no selo aguardando, na palavra "verificado" e na borda da folha nova. É sobretudo o fio que carrega a marca no campo, e isso está certo. O que falta, comparado ao site, é **campo inteiro de cor**: o site alterna escuro, Petróleo e claro em faixas inteiras, e o app usa só o escuro do topo. O Petróleo claro sobre a Névoa não aparece (1,05 para 1), então o segundo campo de cor possível no app é o escuro, descendo além do topo (C3), ou o Petróleo forte (`#147A6E`), que leva qualquer texto branco a 5,2 para 1.

**Topo escuro de 108 px nas telas de tarefa:** funciona como origem do fio e âncora da marca, e 108 px (12 % de 900) é razoável. O que não funciona é o que está dentro dele:

- "Voltar" como botão de contorno no canto em que o olho começa a ler (B4);
- a identidade do papel longe do papel (B5);
- a pipa espetada num fio reto, com cara de alfinete (B6);
- texto de 15 px sobre o padrão de estrelas (B21).

### 6. Peças e divergências entre arquivos

As divergências visíveis estão na tabela da seção 6.1, logo abaixo dos três grupos. As peças que deveriam subir para `fio.css` estão na seção 8.

### 7 e 8

Telas-chave e movimento estão nas seções 7 e 9.

---

## A. Defeitos a corrigir já

| N | Arquivo e quadro | Problema | Mudança exata | Esforço |
|---|---|---|---|---|
| A1 | 40 curva-c, curva-t, aguardando-c, ponto-c, ponto-t | O fio chega à curva por um trecho **horizontal na altura exata do primeiro valor**, antes da primeira data (no computador, de x 72 a x 212 em y 420; no telefone, de x 28 a x 88 em y 355). Lido como gráfico, diz que o valor era 5,2 antes de 11/04/2023: um dado que não existe. | O fio desce em x 72 até 48 px acima do primeiro ponto e entra nele por um arco de raio 32 vindo de cima, parando 11 px antes do ponto, como qualquer trecho. Regra para o LEIA: nenhum trecho do fio fica na altura de um valor fora do intervalo das datas. | pequeno |
| A2 | 20 cena-c, cena-t, aberto-c, erro-c, nome-c, pagina-inteira-c e -t, sem-data-c e -t; 07 conferir-c e -t; 50 alerta-c | **Dois pontos acesos por tela:** o item em dúvida e "Confirmar página" ainda desligado (no 50, o aviso e "Observações da escola"). Com dois anéis, o anel deixa de dizer "é aqui". | Nova peça `.ponto.vazado` (10 px, borda de 1,5 px em `var(--cor-fio)`, miolo `var(--campo)`; no escuro, borda `var(--luz-2)`) para o fim enquanto a ação está desligada. O fim só vira `aceso` quando a ação liga, como já está em decidido-c. No 50 alerta-c, "Observações" fica com ponto comum enquanto houver aviso sem ciente. | pequeno |
| A3 | 20 cena-t e todos os -t do 20; 30 registro-t; 20 -c e 30 registro-c | **O controle do papel tapa o laudo.** No telefone, "Ampliar" cobre a coluna de referência do recorte (em cena-t esconde o fim de "Desejável: Inferior a 170 mg/dL"). No computador, o par "Página 1 de 1 \| Ampliar" fica por cima do canto inferior esquerdo da página (em registro-c, sobre o bloco de glicemia). O documento é a prova (princípio 1) e não pode ficar coberto. | Barra do papel sempre **fora** do papel. No computador: uma linha de 44 px abaixo da página, com "Página 1 de 2" à esquerda e os botões à direita, como já está no 10. No telefone: "Ampliar" numa linha de 44 px embaixo do recorte, alinhado à direita, ou o recorte inteiro como alvo de toque, com a palavra embaixo. Uma peça só: `.papel-barra`. | pequeno |
| A4 | 40 curva-c, curva-t, aguardando-c, ponto-c, ponto-t | "Todos os exames" em `var(--forte)` sobre o campo: 4,31 para 1 em 15 px, abaixo do 4,5 que o próprio LEIA exige. | `.volta { color: var(--tinta); text-decoration-color: var(--forte); }`. O sublinhado verde mantém a cara de link. Ou subir "Todos os exames" para a navegação do topo. | pequeno |
| A5 | 60 criar-c | O botão principal "Enviar para o time conferir" está em Petróleo forte direto no céu escuro: o botão se perde no fundo (2,74 para 1 entre o verde e o escuro) e foge da regra `.escuro .btn` (principal branco no escuro). | Usar o principal do escuro: fundo `var(--branco)`, texto `var(--escuro)`. | pequeno |
| A6 | 60 criancas-c | "Abrir a linha do tempo" tem caixa e sublinhado ao mesmo tempo: dois sinais para a mesma coisa. | Tirar o sublinhado. Melhor ainda, B19. | pequeno |
| A7 | 07 inicio-c; 30 cheia-c, familia-c, essencial-c, filtro-c, muitas-c | "Sobre a criança" com **hierarquia invertida:** o rótulo ("Comunicação") em 600 e tinta forte, o valor ("Frases curtas, com apoio visual.") menor e em tinta-2. Quem lê quer o valor. | Rótulo 14/20, peso 600, `var(--tinta-2)`; valor 16/24 em `var(--tinta)`. O 50 já faz certo, com valor em 20 px. | pequeno |
| A8 | 07 inicio-c; 30 cheia-c, familia-c, essencial-c, filtro-c, pendente-c | "Enviar documento" está **encaixado dentro da constelação**, entre Família e Escola, embaixo de Saúde. A marca vira moldura de botão e o botão quebra o desenho dela. | Tirar o botão da constelação e pôr em x 168, alinhado ao nome, logo abaixo da idade (o topo grande tem uns 60 px livres entre y 200 e y 260). Se ficar perto demais da curva do fio da pipa, a alternativa é o fim da faixa de cima, antes de "Só dado fictício". A constelação fica sozinha. | pequeno |
| A9 | Doca do telefone: 07 inicio-t; 30 cheia-t, essencial-t, vazia-t; 40 curva-t, lista-t, vazio-t | Os links "Linha do tempo" e "Exames" têm 32 px de altura (6 px de respiro em cima e embaixo, mais 20 de linha), abaixo dos 44 px de alvo. | Em `fio.css`: `.doca .nav a { min-height: 44px; display: inline-flex; align-items: center; }`. O 30 registro-t já resolve com 12 px de respiro. | pequeno |
| A10 | Títulos em Redonda no telefone: 07 e 30 inicio-t e cheia-t, 50 inicio-t, 60 criar-t, 30 cheia-t (registro) | Quebras com uma palavra sozinha na última linha ("Ervedal", "Diagnóstica", "criança"). | Em `fio.css`: `.r { text-wrap: balance; }`. | pequeno |
| A11 | 10 lendo-c, lendo-t, sem-leitura-c, recusa-t; passos do 60 | Passos a 38 px um do outro com vão de 11 px: sobram trechos de uns 16 px, e o fio parece tracejado, quebrado. | Para passo de uma linha: `--vao: 7px` e `--entre: 20px` (passos a 48 px). Classe `.fio.passos` em `fio.css`. | pequeno |
| A12 | 07 e 30 cheia-c, essencial-c, pendente-c; 40 aguardando-c | Na mesma tela, o ponto aceso pulsa sem parar e a estrela do selo brilha e cresce 20 % sem parar, a 80 px um do outro, em ciclos de 3,6 s defasados de 1,1 s, com o céu andando atrás. São três movimentos contínuos numa tela de quem tem pressa, contra a regra "uma coisa de cada vez" do LEIA. O brilho em ciclo é também o que mais aproxima a estrela do clichê de IA. | Pulso: `animation-iteration-count: 2` (pulsa quando o fio chega e para). Brilho: uma passada quando o fio chega, depois no máximo a cada 10 s, e de novo ao passar o mouse no registro; tirar o `scale` de `sl-brilho`. Estrela em repouso em `var(--branco)`. Céu: deriva só no topo grande e só nos primeiros 30 s. | pequeno |
| A13 | 40 curva-c, aguardando-c, ponto-c | A nota "Escala: ..." tem cerca de 160 caracteres por linha (980 px a 14 px). | `max-width: 68ch`, 15 px, ou uma frase só: "Eixo de 4,6 a 5,8 %, sem começar em zero." | pequeno |
| A14 | 60 entrar-t | O e-mail "familia.ervedal@email.example" encosta na borda direita do campo. | Campo do telefone com texto de 16 px, ou um e-mail fictício mais curto. | pequeno |

---

## B. Melhorias de acabamento que valem o esforço

| N | Arquivo e quadro | Problema | Mudança exata | Esforço |
|---|---|---|---|---|
| B1 | 07 e 30 cheia-c, muitas-c, familia-c; 30 cheia-t | **Selos que repetem a meta.** "Enviado pela família" e "Conferido" ficam na ponta direita, e a linha de baixo já diz "Conferido pela família". Cada registro vira uma barra com duas etiquetas a 800 px do título, e o olho faz zigue-zague. É a maior fonte de cara de painel. | Selo só para exceção: Aguardando confirmação, Não confirmado, Registro à mão, Lendo. Origem e conferência ficam na meta. Os conferidos ficam limpos, e as exceções aparecem sozinhas. | pequeno |
| B2 | Todos | 23 tamanhos de letra, de 13 a 58 px. | Escala de nove passos, como tokens em `fio.css`. **Redonda:** 58 (nome no topo grande), 40 (título no céu, no 60), 28 (título de tela e de seção), 22 (título de folha e de registro); números em 52 e 32. **Inter:** 18 (texto de leitura: escola e conferência), 16 (texto), 14 (apoio). 13 px só em selo e no ano embaixo da data. Saem 15, 17, 19, 20, 21, 24, 26, 30, 34, 36, 44, 48 e 56. | médio |
| B3 | Campo, `fio.css` | A Névoa vence entre as quatro opções, mas tem a luminância e o matiz frio do cinza de painel. | Quinta opção na `00-sistema.html`, "Névoa Petróleo": `--campo: #E2ECEA; --campo-2: #D3DFDC; --linha-campo: #BFCFCB`. Contrastes idênticos aos de hoje, com matiz de 168°, igual à família Petróleo. O Arthur decide olhando lado a lado. | pequeno |
| B4 | Topo curto de tarefa: 10 (todos -c), 20 (todos -c), 30 registro-c, 50 observacao-c | "Voltar à linha do tempo" e "Voltar sem guardar" são botões de contorno de 44 px no canto em que o olho começa a ler, e pesam mais que o nome da criança. O LEIA diz que o voltar ocupa o lugar da navegação. | Link de navegação: 15/20, peso 600, `var(--luz-2)`, sem caixa, alvo de 44 px, à direita e antes de "Só dado fictício", onde a navegação fica nas telas de seção. No telefone ele já é texto na doca (30 registro-t): fica igual. | pequeno |
| B5 | 10 previa-c, lendo-c, sem-leitura-c; 20 (todos -c); 30 registro-c | A identidade do documento (laboratório, coleta, página, valores lidos) está em duas linhas de 15 px ao lado do nome, longe do papel. | Subir essas linhas para cima da coluna do papel: x 40, y 30 a 80, o laboratório em `var(--luz)` 600 e a coleta e a página em `var(--luz-2)`. À direita da pipa ficam só o nome e uma linha de tarefa ("Conferir valores"). O topo passa a ler como legenda: à esquerda o papel, à direita a criança. | pequeno |
| B6 | Topo curto: 10, 20, 30 registro, 40, 50 observacao (-c e -t) | A pipa fica em cima de um fio reto e parece alfinete ou marcador de mapa. O topo grande tem a barriga da linha, que o curto perdeu. | Deslocar a pipa 40 px à esquerda do x do fio e desenhar a linha com uma barriga (curva quadrática) até o x do fio na borda de baixo do topo (y 108 no computador, 84 no telefone). Refazer os caminhos de `fio-entrada` dos topos curtos. Sem girar a pipa (o manual diz "não girar"). | médio |
| B7 | 20 cena-c e -t, aberto-c, guardado-c e -t, decidido-c e -t | O progresso não aparece no fio: o item decidido perde o ponto e vira barra sem ponto. | Item decidido: ponto cheio `var(--escuro)` de 10 px. Item a decidir: `.vazado`. Item aberto: `aceso`. Fim: vazado até a ação ligar. Lido de cima para baixo, o fio mostra ● ● ◉ ○, e "1 de 2" deixa de ser a única pista. | pequeno |
| B8 | 20 decidido-c, guardado-c, nome-c | O valor decidido aparece em Inter negrita de 17 px, sem o eco do "51 %" grande que motivou a decisão. | "5,1 %" em Redonda 28 na linha da decisão, e "O leitor tinha lido 51 %" em 14 px `var(--tinta-2)`. | pequeno |
| B9 | 10 escolher-c, recusa-c; 20 familia-c | O papel vazio tem dois desenhos (tracejado `tinta-3` na coluna inteira, ou contorno liso). O tracejado de coluna inteira é a "zona de soltar arquivo" de qualquer painel. | Peça única `.papel-vazio`: silhueta de folha A4 (proporção 1 para 1,414; 460 x 650, centrada na coluna), fundo `var(--campo-2)`, linha de 1 px `var(--linha-campo)`, frase em Redonda 22 no terço de cima. O tracejado só aparece enquanto um arquivo é arrastado. O papel mora sempre à esquerda, mesmo quando falta. | pequeno |
| B10 | 10 escolher-c, recusa-c | O trio "Tipo / Tamanho / Páginas", com rótulo cinza e número grande, é padrão de painel de estatística para um dado que cabe numa frase. | "PDF de até 50 MB e 100 páginas.", em 16 px `var(--tinta-2)`, embaixo do botão. A folha fica com uma ação e uma frase. | pequeno |
| B11 | 30 vazia-c | Trio de colunas (Laudo de exame / Outro documento / Exames) dentro de uma folha: é a cara mais "IA" do conjunto. | Tirar a folha. O fio desce da pipa e termina num ponto vazado; ao lado, "A linha do tempo do Benício começa aqui" em Redonda 28, uma frase de 16 px e o botão. | pequeno |
| B12 | 30 registro-c, registro-t | Grade "rótulo cinza / valor" e metade direita vazia embaixo do botão. | Título "Hemograma, Lumeral Medicina Diagnóstica" em Redonda 28 e uma linha: "Coleta em 12/08/2024. Laudo liberado em 13/08/2024." Embaixo dos passos do fio, "Valores deste laudo": uma lista em texto (nome, valor, unidade), cada nome levando à sua curva. Sem cor e sem marca no papel. O vazio vira prova. | médio |
| B13 | 40 curva-c, curva-t | **Curva achatada.** No computador, 210 px de altura para 1000 de largura (5 para 1); no telefone, 120 px. O "5,4 %" de 52 px no canto é o herói, e a curva vira rodapé; o 5,4 aparece duas vezes. | Área do gráfico com 320 px de altura no computador (eixo de y 300 a y 620) e 180 no telefone, **mantendo a regra dos 20 % em torno do meio**: muda o tamanho, não a amplitude, e a forma continua honesta. Pontos de 12 px, aceso de 16; valores em Redonda 28. Tirar o bloco "Último valor": o último ponto leva "5,4 %" em Redonda 32 e, logo abaixo, "12/08/2024, Lumeral", à direita do ponto. A tabela desce para baixo da dobra e continua sendo a equivalente. | médio |
| B14 | 40 ponto-c | O balão do ponto cobre o trecho do fio entre 5,0 e 5,4. | Balão sempre acima da linha, preso ao ponto por um traço de 1 px e 16 px; quando não couber, ocupa o lugar da nota de escala embaixo do gráfico. | pequeno |
| B15 | 40 lista-c, lista-t | O fio na margem esquerda, com um ponto por cartão, não liga nada. São quatro cartões iguais. | O fio termina no título "Exames com mais de um valor" (fim), ou vira o eixo do tempo (C4). Os cartões viram linhas sobre o campo, separadas por 1 px `var(--linha-campo)`; a folha branca aparece só na linha em foco ou ao passar o mouse. | pequeno |
| B16 | 07 e 30 cheia-c, coluna direita | "Exames com mais de um ponto" usa bolinhas Petróleo como marcador (o ponto é do fio) e repete "3 conferidos" quatro vezes. | Trocar a bolinha pela mini-curva do 40 (`.mini`, 72 x 20, só pontos e fio, sem rótulo) e mostrar o último valor em 14 px `var(--tinta)`. "3 conferidos" sai; o título vira "4 exames em curva". Cumpre "o médico vê todas as curvas de uma vez" já na casa. | médio |
| B17 | Topo grande: 07, 30, 50 (-c) | A constelação tem 450 px, e a estrela grande desligada (Escola, `luz-3`, cerca de 78 px) pesa mais que a pequena acesa (Saúde, branca). | Constelação em escala 0,8 (360 px), centrada na altura do nome (y 140). A proporção das estrelas é da marca e não muda. Rótulo desligado em 14 px `var(--luz-3)`; rótulo aceso em 15 px, peso 600, `var(--luz)`. | pequeno |
| B18 | Topo grande no telefone: 07, 30, 50 (-t) | 248 px de topo (29 % da tela). A constelação em fila, com rótulos embaixo, parece barra de abas e dá vontade de tocar. | Nome em Redonda 28 com `text-wrap: balance`; constelação 70 % menor, à direita do nome, com rótulo só na estrela acesa ("Família, você"). O topo cai para cerca de 196 px. | médio |
| B19 | 60 criancas-c, criancas-t | Os três botões repetidos competem com a pipa, que já é a criança. | Pipa, fio e nome formam um alvo só (um link), com foco visível em volta do conjunto. "Abrir a linha do tempo" vira texto de 14 px `var(--luz-2)` embaixo do nome, sem caixa. | pequeno |
| B20 | 60 entrar-c | A constelação flutua baixa (y 430 a 600) e "Prova de conceito..." fica solto no canto. A metade direita parece sobra. | Constelação em escala 1,2, com o topo alinhado ao topo da folha (y 396) e centrada entre x 940 e x 1392. "Prova de conceito..." vai para baixo dos passos, em x 264, ou para junto de "Só dado fictício". | pequeno |
| B21 | 60 (todos); topo curto | Texto de 13 a 15 px direto sobre o padrão de estrelas. O manual, na seção 10, diz: "Não ponha texto pequeno em cima do padrão escuro". | Peça `.ceu-liso`: a coluna de conteúdo do 60 (x 200 a 880) fica só em `var(--escuro)`, sem estrelas, com borda seca e sem degradê. No topo curto, o padrão começa depois do bloco de texto. | pequeno |
| B22 | 50 inicio-c, alerta-c, guardada-c, ciente-c | Em "Observações da escola", título e botão ficam numa coluna e os cartões em outra, fora do fio. Não há coluna de data, ao contrário do 30. | Cada aviso e cada observação vira item do fio, com a data à esquerda em Redonda 24, como no 30 ("hoje", "26/11"). "Nova observação" fica ao lado do título da seção. A casa da escola passa a falar a mesma gramática da linha do tempo. | médio |
| B23 | 50 observacao-c, limite-c, falhou-c | A coluna de 640 px fica entre dois vazios, e a professora escreve sem ver o cartão. | "Sobre a criança" compacto à direita (x 1080 a 1400), só para leitura, para escrever com o contexto à vista. | pequeno |
| B24 | 50 observacao-c e -t | Os botões de tema ("Rotina" selecionado em Petróleo claro com borda forte) têm a cara do selo "Conferido". | Escolha selecionada: fundo `var(--escuro)`, texto branco. Não selecionada: branco com linha. Selo nunca é clicável, escolha sempre é. | pequeno |
| B25 | 07, 20, 30 (meta das folhas) | "verificado" em Petróleo forte e negrito, no meio da frase, lê como link (forte é a cor do link). | "verificado" em 600 `var(--tinta)`; "não verificado" em 600 `var(--tinta-2)`. | pequeno |
| B26 | 07, 30 (datas no fio) | "05 set" e "09 dez", com zero à esquerda, é formato de máquina. | "5 set" e "9 dez". A Redonda, com algarismos de mesma largura e alinhada à direita, continua alinhando. | pequeno |
| B27 | 30 muitas-c | O selo "Não confirmado" em `campo-2` cheio parece botão desligado. | Selo com linha de 1 px `var(--tinta-2)`, texto `var(--tinta)`, sem fundo. Decidir no sistema junto com B1. | pequeno |
| B28 | Todos | "Só dado fictício" tem 12 px: o aviso obrigatório é a menor letra do sistema. | 13 px, com altura de 28 px. | pequeno |
| B29 | 07 e 30, topo grande (`fio.js`) | O nome entra em foco de 0,2 s a 1,3 s, e o fio começa a 0,9 s. Os dois andam juntos. | `data-fio-atraso="1.2"` no topo grande, para o fio sair quando o nome termina. | pequeno |
| B30 | 20 confirmado-t | Na tela de tarefa do telefone, as duas ações vão dentro da folha e a doca some; sobram 250 px de campo vazio. | "Ver na linha do tempo" na doca de tarefa, onde o fio termina; "Ver os exames" como link embaixo da folha. | pequeno |

---

## C. Ideias mais ousadas

| N | Arquivo e quadro | A ideia | Mudança exata | Risco | Esforço |
|---|---|---|---|---|---|
| C1 | 20 confirmado-c e -t (e 50 guardada) | **O fio puxa a pipa.** O momento autoral de confirmar a página, sem confete. | Ao tocar "Confirmar página": (1) o trecho que falta até o fim se desenha (200 ms); (2) o ponto do fim passa de vazado a cheio, crescendo de 0,4 a 1 (300 ms, `var(--saida)`), como o "nó" que acende no site; (3) a pipa do topo sobe 6 px e volta (600 ms, uma vez só); (4) a estrela do selo dá a última passada e o selo vira "Conferido". Menos de 1 s no total. Com "menos movimento", nada disso acontece. | Graça demais numa ferramenta clínica. Se atrasar o próximo clique, irrita. Nunca bloquear: a tela muda na hora e o movimento corre por cima. | médio |
| C2 | 30 cheia-c e -t | **Varal.** Cada laudo leva a miniatura da primeira página presa ao seu ponto. | Miniatura de 48 x 68 (papel com linha de 1 px), à esquerda do título, pendurada no ponto. Registro à mão fica só com o ponto. A tela vazia já diz "Cada documento enviado fica pendurado neste fio"; aqui isso aparece de verdade, e o princípio "o documento é a prova" fica visível na lista. | Miniatura ilegível vira textura; pesa para carregar; vem a tentação de marcar a miniatura, o que é proibido. | médio |
| C3 | 07 e 30 cheia-c; 50 inicio-c | **O céu desce pela direita.** O escuro do topo continua pela coluna direita até o pé da tela, em L invertido. | "Sobre a criança" em texto `var(--luz)` sobre `.ceu-liso`, logo abaixo da constelação de quem cuida. Os papéis brancos ficam no campo claro, à esquerda; o que a família escreve fica no céu. É o "campo inteiro de cor" do site levado ao app. | Pode parecer barra lateral de painel; leitura longa em fundo escuro cansa; na escola a área clara encolhe. | médio |
| C4 | 40 lista-c | **O fio vira o eixo do tempo.** | O fio desce da pipa, dobra com raio 24 e corre na horizontal como eixo (2023 \| 2024) acima das linhas; cada mini-curva fica pendurada embaixo, nas mesmas datas, com traços de 1 px descendo das marcas de ano. | Um trecho horizontal do fio pode ser lido como valor (o mesmo problema de A1): precisa de marcas de ano claras e nunca ficar na altura de um dado. | médio |
| C5 | 60 aguardando-c, criar-c, entrar-c; 20 familia-c | **A constelação acende com o acesso.** | Na metade direita do céu, a constelação mostra quem já está ligado: Família acesa (você), Saúde e Escola em `var(--linha-escura)` até alguém aceitar o convite. Em 20 familia-c, na metade sem papel, mostra que por enquanto só a Família vê. O vazio vira estado. | A estrela apagada, com 1,66 para 1, quase some; pode parecer barra de progresso; a marca fica em dois tons por mais tempo. | pequeno |
| C6 | 10 lendo-c, lendo-t | **"Lendo" é o fio sendo fiado.** | No lugar do selo "Lendo", o trecho do fio até o ponto da página em leitura se desenha devagar (de 0 a 100 % em 2,4 s, pausa de 1 s, repete), sem número; quando a leitura acaba, o ponto acende. Depois de 30 s, para e mostra "Ainda lendo". Com "menos movimento", volta o selo. | É um indicador de carregamento com outra roupa; movimento infinito; não pode sugerir porcentagem. | pequeno |

---

## 6.1 Divergências visíveis entre arquivos (o que deveria ser a mesma peça)

| Peça | Como aparece em cada arquivo |
|---|---|
| Barra do papel | No 10, texto "Página 1 de 2" e dois botões separados, **fora** do papel. No 20 e no 30 registro-c, um par segmentado "Página 1 de 1 \| Ampliar" **por cima** da borda do papel. No telefone (20, 30), "Ampliar" flutua sobre o recorte. |
| Voltar | Botão de contorno no topo (10, 20, 30 registro-c, 50 observacao-c "Voltar sem guardar"); link de texto na doca escura (30 registro-t); botão de contorno na doca clara (10 lendo-t "Voltar à linha do tempo"). |
| Principal no escuro | Branco (07 e 30 "Enviar documento", docas do telefone); Petróleo forte (60 criar-c). |
| Papel vazio | Tracejado `tinta-3` na coluna inteira (10 escolher-c); contorno liso (20 familia-c). |
| Ponto por vir | Vazado (60, 30 erro-c), mas fora de `fio.css`. O 20 usa `aceso` no fim desligado. |
| Passos no fio | Inter 600 de 16 px com a meta ao lado na mesma linha (10); título com uma linha embaixo (60, 30 registro "Enviado em..."). |
| Link | "Todos os exames" sublinhado em forte sobre o campo (40); "Abrir a linha do tempo" sublinhado dentro de caixa (60); "Mandar outro código" sublinhado em forte sobre branco (40 baixar, 60). |
| Selos | Peças novas fora do sistema: "Não confirmado" em `campo-2` cheio (30), "Aguardando leitura" (10 demorando), "Lendo" com fundo branco. Os botões de tema do 50 têm a cara do selo "Conferido". |
| Sobre a criança | Coluna com rótulo forte e valor fraco (30); faixa de quatro colunas com valor de 20 px (50); pilha no telefone. Três hierarquias para o mesmo conteúdo. |
| Data do item no fio | Redonda 24 numa coluna à esquerda (30); dentro do texto, "hoje às 7h40" (50); Redonda 20 numa linha acima do cartão (30 telefone). |
| Topo | Cinco variantes: grande (07, 30, 50, este sem idade nem navegação); curto de tarefa, com a pipa no x do fio e o Voltar à esquerda (10, 20, 30 registro, 50 observação); curto de seção, com a pipa à esquerda e a navegação à direita (40); compacto ao rolar (30 muitas-c); céu inteiro (60). Mais o 50 sem-acesso, só com a pipa. É defensável, mas precisa estar escrito no LEIA, com a regra "a pipa fica sobre o x do fio". |
| Detalhe do ponto | Balão sobre o gráfico (40 computador); folha branca no pé (40 telefone). Ambos servem, mas a borda e o respiro diferem. |
| Folha de detalhe | Grade rótulo e valor (30 registro-c, registro-t); frase (20 confirmado-c). |
| Aviso de fictício | Selo "Só dado fictício" em toda tela, e uma segunda frase solta "Prova de conceito..." no 60 entrar-c e entrar-t. |
| Doca do telefone | Coerente e vale escrever a regra: tela de seção usa doca escura, com navegação e principal branco; tela de tarefa usa doca clara, com o fim do fio e o principal em forte. Quebram a regra o 20 confirmado-t (sem doca) e o 50 alerta-t (principal de contorno na doca escura, porque o principal da tela é "Ciente"; está certo, mas precisa estar escrito). |

---

## 7. As telas-chave, uma a uma

**20 cena-c (a cena do vídeo).** O olho vai primeiro para o papel, a maior área branca e a mais densa, e logo depois para o "51 %". Para a cena, é a ordem certa: "isto está no papel, isto o leitor leu". O fio no vão entre papel e decisões é a melhor decisão do conjunto. O que tira a força:

- dois anéis acesos (A2);
- o progresso invisível (B7);
- a barra do papel tapando o laudo (A3);
- o "1 de 2" pequeno lá na ponta;
- o Voltar pesado e a identidade do papel longe do papel (B4, B5).

Com isso resolvido e o C1 no fim, a cena se conta sozinha em dez segundos: o fio desce, o anel pede, a pessoa digita, o ponto se fecha e a pipa dá o puxão.

**20 cena-t.** Boa adaptação: a faixa do papel em cima, o item aceso, o fio terminando na doca de tarefa. Falta o mesmo de cima, mais "Ampliar" cobrindo a referência (A3). "Não é exame" sozinho numa segunda linha está certo.

**30 cheia-c.** O olho vai, nesta ordem: o nome, a pipa, a constelação (grande demais), o botão branco dentro dela e, só depois, o registro aceso. Para a médica, o registro aceso deveria ser o segundo. Isso se resolve com A8, B17 e B1: tirar o botão da constelação, encolher a constelação e limpar os selos dos conferidos. A coluna de datas em Redonda é o que dá caráter; pede só "5 set" (B26) e, se houver coragem, a miniatura do papel (C2). A coluna direita precisa de A7 e B16.

**30 cheia-t.** O topo tem 248 px e engole um terço da tela (B18). A data em Redonda 20 acima de cada folha funciona muito bem no telefone. Os dois selos em linhas separadas (aguardando e origem) pedem B1. O título do Hemograma termina com uma palavra sozinha (A10).

**40 curva-c.** É a ideia mais forte do sistema e a mais tímida na execução: um gráfico achatado de 5 para 1, com o número do canto roubando a cena, e um trecho de fio que inventa um dado (A1). Para dar presença sem dramatizar o dado: altura de 320 px com a mesma regra dos 20 %, de modo que a forma não fique mais inclinada do que é, só maior; rótulos em Redonda 28; e o último valor dito uma vez só, junto do último ponto (B13). Sem faixa, sem cor e sem seta.

**40 curva-t.** Mesma correção, com 180 px de altura. A tabela embaixo, em folha, está certa.

**40 lista-c.** É a tela com mais cara de painel: quatro cartões iguais, o fio de enfeite e uma tabela em caixa. As mini-curvas estão boas. Proposta: linhas sobre o campo em vez de cartões (B15) e, se der, o fio como eixo do tempo comum (C4), que transforma "quatro gráficos" em "uma partitura" lida de uma vez, que é a promessa do produto.

**50 inicio-c.** O olho vai para o nome, depois para a estrela acesa da Escola ("Você") e depois para "Sobre a criança". É a ordem certa para a escola. A faixa de quatro colunas com valores de 20 px é a melhor versão de "Sobre a criança" do conjunto e deveria virar o padrão (A7). A última linha desmonta a composição: título e botão à esquerda, cartões à direita, fora do fio. Passar para a gramática do 30, com data à esquerda e cada observação pendurada (B22). Sobram 170 px embaixo, e está bem.

**60 entrar-c.** Forte: o título grande em Redonda, a pipa grande e o fio que vira passos. É a tela que mais parece a marca. Duas coisas: a constelação flutuando sem alinhamento, com o "Prova de conceito" solto (B20), e o texto pequeno sobre o padrão escuro (B21). Com C5, a metade direita passa a dizer quem já está ligado.

**60 criancas-c.** A melhor ideia de expressão do conjunto: três pipas, três crianças, cada uma na sua altura. O que atrapalha são os três botões iguais com sublinhado (A6, B19). Pipa e nome devem ser o alvo.

---

## 8. Peças que deveriam subir para `fio.css` como peça única do sistema

1. **`.ponto.vazado`** (por vir, ou fim com a ação desligada) e **`.ponto.feito`** (decidido), junto com a regra "um `aceso` por tela".
2. **`.fio.passos`** (passo de uma linha: vão de 7 px e entre de 20 px) e a versão no escuro (`.escuro .fio`, com `--cor-fio: var(--luz-2)`), que hoje está só no 60.
3. **`.topo-curto`**, com as variantes `tarefa` (pipa sobre o x do fio, identidade do papel à esquerda, voltar à direita) e `secao` (pipa à esquerda, navegação à direita), e os caminhos de `fio-entrada` com a barriga (B6).
4. **`.voltar`** como item de `.nav`, nunca botão.
5. **`.papel-barra`** (contador, anterior e próxima, Ampliar, sempre fora do papel) e **`.papel-vazio`** (silhueta A4).
6. **`.doca.secao`** (escura, navegação com 44 px, principal branco) e **`.doca.tarefa`** (campo, linha de 1 px, fim do fio, principal em forte).
7. **`.registro`**: item da linha do tempo, com título em Redonda 22, meta de 15 px, selo só de exceção e miniatura opcional.
8. **`.fio-data`**: já existe; acrescentar o formato "5 set" sem zero e o ano em 13 px.
9. **`.sobre`**: o cartão "Sobre a criança", em dois arranjos (coluna e faixa) com a mesma hierarquia (rótulo 14 `tinta-2`, valor 16 a 20 `tinta`).
10. **`.curva`, `.mini`, `.balao` e `.folha-ponto`**, que hoje estão em `geradores/40-exames.css`, com a regra de entrada do fio (A1).
11. **`.tabela`**: a tabela equivalente ao gráfico.
12. **`.aviso`**: a faixa "laudo aguardando", do 40.
13. **`.escolha`**: os botões de tema do 50, desenhados para nunca parecer selo (B24).
14. **`.campo.errado`** (código não aceito, sem cor de erro) e **`.contador`** ("77 de 1.000").
15. **`.link`**, com a regra por fundo: `tinta` com sublinhado em forte sobre o campo; forte sobre branco; `luz` sobre escuro.
16. **Principal no escuro sempre branco**, reforçado com uma nota no comentário (corrige o 60).
17. **`.cons`**: escala, rótulo aceso e apagado, e a variante do telefone (B17, B18).
18. **`.ceu-liso`**: escuro sem estrelas, atrás de texto pequeno (B21).
19. **Tokens de letra** (a escala de nove passos de B2) e `.r { text-wrap: balance; }`.
20. **Selos novos decididos de uma vez:** `nao-confirmado` e `aguardando-leitura` entram ou saem; `conferido` e `familia` deixam de ser usados quando repetem a meta (B1).
21. **Movimento:** `.ponto.pulsa` com duas repetições; `sl-brilho` sem `scale`, uma passada ao chegar e no máximo a cada 10 s; e, se aprovado, o puxão da pipa (`sl-puxa`) do C1.

---

## 9. Movimento

**O desenho do fio** (`fio.js` mede cada trecho e distribui o tempo numa saída cúbica, para a ponta descer de uma vez só) é excelente: é o único movimento do conjunto que conta alguma coisa (a linha chega ao que importa). Fica como está.

**O nome entrando em foco** é bonito no topo grande e só nele. Sobrepõe-se ao começo do fio por 0,4 s (B29).

**Movimento demais ao mesmo tempo:** sim, nas telas com registro aguardando. São o céu andando, o anel pulsando a cada 3,6 s e a estrela brilhando e crescendo a cada 3,6 s, defasada 1,1 s, no mesmo registro. Para quem abre a tela entre duas consultas, isso é ruído contínuo. E o brilho repetido é justamente o que põe a estrela na família do ícone de IA. A correção está em A12: cada coisa acontece quando chega e depois para.

**O momento autoral:** C1, "o fio puxa a pipa". Usa só o que a marca já tem (o nó que acende, do site, e a pipa que balança, também do site), dura menos de 1 s, acontece uma vez, no único instante em que a pessoa fez algo que não volta atrás, e diz exatamente isso: o papel ficou preso à história da criança. Nada de confete, nada de verde de "deu certo".
