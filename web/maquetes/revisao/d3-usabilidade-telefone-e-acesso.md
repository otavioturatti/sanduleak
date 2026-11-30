# D3. Usabilidade no telefone e acessibilidade das maquetes do fio

Revisão de 28/11/2026, só leitura, sobre os quadros de telefone (390 x 844) de `web/maquetes/07-o-fio.html`, `10-enviar.html`, `20-conferir.html`, `30-linha-do-tempo.html`, `40-exames.html`, `50-escola.html` e `60-entrar.html` (33 quadros). Nenhum arquivo do repositório foi alterado.

**Como foi medido.** Cada quadro foi aberto no Chrome sem janela (Playwright, `?tela=<código>&still=1`, janela de 390 x 844, escala 1). Um script mediu largura e altura de todo `button`, `a`, `input`, `textarea`, rótulo de escolha e ponto de curva; o tamanho, a cor e o fundo de todo texto (contraste pela fórmula da WCAG); a ordem dos títulos; o que fica atrás da doca; e o papel do laudo (escala, posição, botão por cima). As capturas foram olhadas uma a uma. Scripts e dados brutos ficam ao lado deste arquivo, em `revisao/d3/` (`medir-tel.cjs`, `medidas.json`, `resumo.txt`, `larguras.cjs`, e as simulações de teclado `teclado-*.png`).

**Premissas (estimativas, não medidas em aparelho).** A maquete tem 844 px de altura, mas a página que a pessoa vê é menor:
- Safari no iPhone de 390 x 844 com as barras abertas: cerca de 660 px de página.
- Com o teclado decimal aberto e a barra de acessórios do iOS: sobram cerca de 450 a 500 px. Simulei com 470 px.
- Desde o Chrome 108 no Android, e sempre no iOS, o teclado não encolhe a página: o que está preso ao pé (a doca) fica escondido atrás do teclado.

Escala de gravidade de Nielsen: 4 impede a tarefa, 3 grave, 2 menor, 1 cosmético.

**Contagem:** 2 problemas de gravidade 4, 11 de gravidade 3, 25 de gravidade 2, 8 de gravidade 1 (46 no total).

---

## 1. Problemas, do mais grave ao menos grave

| # | Grav. | Arquivo e quadro | O que acontece com a pessoa | Prova | Correção exata |
|---|---|---|---|---|---|
| 1 | 4 | 20-conferir: cena-t, guardado-t, decidido-t, pagina-inteira-t, sem-data-t; 07-o-fio: conferir-t; 30: registro-t | A mãe não consegue ler o laudo na faixa e, portanto, não consegue comparar o número lido com o papel. Sem comparar, a conferência vira chute ou ela desiste. | A página de 1240 px aparece com 348 px de largura (escala 0,2806). O algarismo do resultado tem 13 px de altura no original e 3,6 px na tela, o equivalente a letra de cerca de 5 px. Filmado, nada se lê. | Trocar o recorte reduzido pela "lupa" arrastável da seção 5: papel em escala de leitura (cerca de 0,85, algarismo com cerca de 11 px), arrastar com um dedo, pinça, posição lembrada. |
| 2 | 4 | 20-conferir: sem-data-t; 10-enviar: sem-leitura-t; 60-entrar: criar-t | O campo pede "dd/mm/aaaa", mas o teclado numérico do iPhone só tem 0 a 9: a barra não existe. Se o campo não puser a barra sozinho, a data nunca fica válida e "Confirmar página" ou "Registrar" ficam desligados para sempre. | `inputmode="numeric"` com `placeholder="dd/mm/aaaa"` (sem-data-t, sem-leitura-t); `value="31/08/2017"` com `inputmode="numeric"` (criar-t). Nenhuma maquete diz que há máscara. | Máscara que aceita só algarismos e insere as barras: "19032024" vira "19/03/2024". Exemplo visível embaixo do campo: "Exemplo: 19/03/2024". `autocomplete="off"`. Se a data estiver incompleta, dizer o que falta ("Falta o ano"), não só desligar o botão. |
| 3 | 3 | 20-conferir: cena-t (item 2), guardado-t, pagina-inteira-t | Na maioria dos itens o número que ela precisa achar nem está no recorte. Ela não sabe que precisa ampliar e procura no lugar errado. | Faixa de 220 px mostra o original até y = 780: Glicose, HbA1c, Colesterol total, HDL, LDL, Triglicerídeos (6 de 17). GAMA GT está em y = 873 a 886, abaixo do corte. Faixa curta de 150 px (página inteira) mostra até y = 531: só Glicose e HbA1c; o item da vez, Colesterol total (y = 528 a 541), fica cortado no meio; os itens 4 a 17 ficam fora. | Mesma lupa da seção 5. A posição em que a pessoa deixou o papel fica guardada de um item para o outro: na página inteira os itens vêm na ordem do laudo, então o próximo costuma estar logo abaixo e ela só arrasta um pouco. |
| 4 | 3 | 20-conferir e 07-o-fio: todos os quadros com papel; 10-enviar: previa-t, sem-leitura-t; 30: registro-t | "Ampliar" é a única saída para ler o papel, mas o estado aberto não existe no telefone. Não se sabe como ela volta, se o "5,1" digitado continua, nem o que acontece com o teclado. | Só legendas: "Ampliar abre em tela cheia" (10 previa-t), "Ampliar abre a página inteira" (30 registro-t). Nenhum quadro desenhado. Tocar em "Ampliar" com o teclado aberto fecha o teclado. | Desenhar o quadro "papel em tela cheia" da seção 5: o papel ocupa a tela, "Voltar à conferência" em cima à esquerda (44 x 160 px), e uma barra presa embaixo com o mesmo campo "Valor que está no laudo" e "Guardar", com o que ela já digitou. O voltar do sistema fecha só a tela cheia. |
| 5 | 3 | 10-enviar: escolher-t, previa-t, recusa-t, sem-leitura-t; 20-conferir: cena-t, guardado-t, decidido-t, pagina-inteira-t, sem-data-t | Não há "Voltar" em nenhuma tela de tarefa do telefone. Com o app instalado na tela inicial (sem barra do navegador), o iPhone não tem botão de voltar: ela fica presa. Com o gesto de voltar, perde o que digitou sem aviso. | No computador há `.voltar` no topo (".cf .voltar", ".ev .voltar"). No telefone, a doca só tem a ação da tarefa. Só lendo-t tem "Voltar à linha do tempo". | "Voltar" de texto, 44 px de altura e 72 px de largura, no canto direito do topo curto (y = 20 a 64). "Só dado fictício" desce para a linha de contexto ("Só dado fictício. Laudo Quelvara, coleta 19/03/2024"). O voltar do sistema também funciona (uma entrada de histórico por passo). Com número digitado e não guardado: perguntar "Sair sem guardar 5,1?". |
| 6 | 3 | 10-enviar: lendo-t e recusa-t | A tela manda a mãe sair. Se o arquivo for recusado enquanto ela está fora, o laudo some da linha do tempo e ninguém avisa. Ela acha que enviou. | lendo-t: "Pode sair desta tela. A leitura segue com o telefone fechado, e o laudo já aparece na linha do tempo." Legenda de recusa-t: "o documento recusado não aparece na linha do tempo (LinhaDoTempo.cs). Este aviso só existe nesta tela." | No back: o envio recusado aparece só para quem enviou, na linha do tempo, como "Este arquivo não abriu. Envie de novo", até ela abrir o aviso. Enquanto isso não existir, lendo-t não promete: "Pode fechar o telefone. Volte à linha do tempo daqui a alguns minutos para conferir o laudo." |
| 7 | 3 | 40-exames: curva-t e ponto-t | Para chegar a "Ver o documento" ou "Baixar" de um valor, ela precisa acertar um ponto de 10 px com o dedo. A tabela embaixo não responde ao toque. | `circle.pt` com r = 5: 10 x 10 px; o aceso, 14 x 14. Linhas de `.tab-t` sem botão nem link. | Cada linha da tabela vira botão de 44 px de altura ("17/10/2023, 5,0 %, Quelvara"). Cada ponto ganha um alvo invisível de 44 x 44 (círculo transparente de raio 22), sem mudar o desenho. Com muitos pontos próximos, o caminho no telefone é a tabela. |
| 8 | 3 | 20-conferir: guardado-t, decidido-t, sem-data-t, confirmado-t | "Fora da curva" é expressão popular para "fora do normal". A mãe lê "GAMA GT: fora da curva" e entende que o valor do filho está alterado. Fere a regra de nunca indicar valor (D78). | decidido-t: "GAMA GT: fora da curva"; guardado-t: botão "Deixar de fora da curva" e "Por enquanto este valor fica de fora da curva". | "GAMA GT: não vai para os gráficos"; botão "Deixar fora dos gráficos"; ver frases na seção 9. Trocar "curva" por "gráfico" em todo texto para a família. |
| 9 | 3 | 07 inicio-t; 30 cheia-t, vazia-t, essencial-t; 50 inicio-t, alerta-t, vazio-t; 60 todos; todos os quadros com `.pulsa` ou selo "Aguardando confirmação" | Três movimentos sem fim ao mesmo tempo (céu andando, ponto pulsando, brilho da estrela). Para parte do público (crianças e familiares autistas) é ruído visual constante perto do botão principal. Não há como parar na página. | `.ceu-anda`: 90 s, `infinite`. `.ponto.pulsa::after`: 3,6 s, `infinite`. `.selo.aconferir .estrela`: 3,6 s, `infinite`, com escala 1,2. Só param com "reduzir movimento" do sistema. WCAG 2.2.2 pede um meio na própria página. | Pulso com `animation-iteration-count: 3` e para. Brilho da estrela: duas passagens e para. Céu parado no telefone (ou uma passagem de 20 s). Chave "Movimento: ligado ou desligado" no menu da conta, guardada na conta. Manter o que já existe para `prefers-reduced-motion`. |
| 10 | 3 | 20-conferir: cena-t (vídeo) | Filmada no telefone, a cena perde a prova: o "5,1" do papel não se lê, então ninguém vê que o papel diz 5,1 e o sistema leu 51. | No papel, 3,6 px de algarismo. Também ilegíveis filmados: "1 de 2" (13 px), "O leitor leu" (13 px), "Faltam 2 decisões" (14 px). Legíveis: "51 %" (40 px) e "5,1" no campo (18 px). | Gravar com a gravação de tela do próprio aparelho, nunca filmar a tela com outra câmera. Montar o quadro da cena com a lupa já arrastada pela pessoa até a linha da HbA1c (algarismo com cerca de 11 px) e, na edição, ampliar 2 vezes a faixa e o campo. |
| 11 | 3 | 10-enviar: escolher-t | O botão principal, no lugar mais fácil do polegar, é "Fotografar", que hoje não funciona. Ela toca, falha e desiste. | Legenda: "'Fotografar' depende de uma etapa futura... Até lá, só 'Escolher PDF' funciona." A lista "O que entra" promete "Foto do papel (vira PDF no telefone)". | Enquanto a foto não virar PDF: "Escolher PDF" é o único botão e é o principal; "Fotografar" sai da tela (não fica desligado sem explicação); a lista não promete foto. |
| 12 | 3 | 20-conferir: pagina-inteira-t | Com 17 itens, cada item decidido vira um cartão acima do item da vez: o item e a faixa descem e saem da tela. Nada diz que ela pode parar e continuar depois. Vira castigo. | Com 2 decididos, o item da vez já começa em y = 383. Cada decidido soma cerca de 64 px; com 10, o item da vez começaria perto de y = 900, fora dos 844. | Decididos recolhem numa linha só: "2 conferidos" e "Ver". "Guardar" abre o próximo, mantém o teclado aberto e o papel onde estava. Frase fixa: "O que você guarda fica guardado. Pode parar e continuar depois." (confirmar com o back). Quando a página inteira está em dúvida, oferecer "A foto ficou difícil de ler? Envie outra" (depende do back). |
| 13 | 3 | 60-entrar: aguardando-t | Depois de criar o histórico, a mãe não sabe quando volta nem é avisada. A maioria não volta. | "Uma pessoa do time confere os documentos. Não há prazo definido." "A decisão aparece aqui. Não mandamos aviso: entre de novo para ver." | No back: aviso por e-mail (e SMS, se houver) quando o time decidir. Texto: "Avisamos por e-mail quando acabar." Sem o aviso, o texto ao menos diz o que fazer: "Entre de novo amanhã para ver a decisão." |
| 14 | 2 | 07 inicio-t; 30 cheia-t, vazia-t; 40 lista-t, curva-t, vazio-t | Links da navegação da doca com 33 px de altura: o dedo erra, sobretudo com uma mão. | "Linha do tempo" 104 x 33; "Exames" 53 x 33 (`.nav a { padding: 6px 0 }`, 14 px). | `.doca .nav a { padding: 12px 0; font-size: 15px; line-height: 20px }` (44 px de altura); `gap: 12px`. Cabe: 16 + 111 + 12 + 57 + 12 + 160 (botão) + 16 = 384 px. |
| 15 | 2 | 40-exames: curva-t, ponto-t | "Todos os exames" está abaixo do contraste mínimo e no canto de cima, longe do polegar. | `.volta` #147A6E sobre o campo #E5EBEB: 4,31 para 1 (a regra do próprio sistema proíbe Petróleo forte sobre o campo). Fica em y = 88 a 132, x = 48. | Cor `var(--tinta)` sublinhada (11,82 para 1). E levar a volta também para a doca, como em registro-t ("Voltar" à esquerda do botão). |
| 16 | 2 | 10-enviar: sem-leitura-t | O texto de exemplo do campo de data some no Safari. | Sem regra de placeholder em 10-enviar: o Chrome usa #757575 (4,61 para 1), o Safari usa um cinza claro (cerca de #A9A9A9, 2,35 para 1). A regra só existe em 20-conferir. | Levar `.campo input::placeholder { color: var(--tinta-3); opacity: 1; }` para `fio.css` (4,95 para 1 sobre branco). E nunca usar placeholder como única instrução (ver item 2). |
| 17 | 2 | 20-conferir e 07: todos os -t; topos curtos de 10, 20, 30, 40, 50 | Os textos de que a mãe mais precisa na conferência estão entre os menores da tela. | Rótulo do campo "Valor que está no laudo": 13 px. "O leitor leu", "Referência impressa": 13 px. "1 de 2": 13 px. Linha de contexto do topo: 13 px. Selos: 13 px. "Só dado fictício": 12 px. Tabela equivalente ao gráfico: 13 px. | Rótulo do campo 16/22, peso 600. "O sistema leu" e "Referência no papel" 14/20. "1 de 2" 15. Contexto do topo 14/20. Selos 14. "Só dado fictício" 13. Tabela da curva 15/22. Tabela completa na seção 4. |
| 18 | 2 | Todos os -t | Quase todo texto de corpo está em 14 ou 15 px. Para leitura cansada, à noite, com o telefone na mão esquerda, é pouco. | `.motivo` 15; `.texto` 15; `.depois` 14; `.nota` 14; `.meta` 14; `dd` de "Sobre a criança" na linha do tempo 15; `.tarefa p` 15. | Corpo 16/24 no telefone. Texto de apoio (`.meta`, `.nota`) 14/20 no mínimo e nunca para instrução. |
| 19 | 2 | 20 cena-t, guardado-t, decidido-t, sem-data-t; 40 lista-t; 50 inicio-t; 10 previa-t; 60 criar-t, criancas-t; 30 registro-t | Botões com uma palavra só. Quem usa leitor de tela ouve "Ver, botão" sem saber o quê; quem enxerga também hesita. | "Ver" (15 valores, aviso, observações, 10 exames), "Abrir" (GAMA GT), "Mudar" (Hemoglobina glicada), "Trocar" (arquivo), "Escolher" (documento), "Ampliar", "Fechar", "Voltar", e três "Abrir a linha do tempo" iguais. | Texto visível: "Ver os 15", "Ver o aviso", "Ver as 2 observações", "Mudar o valor", "Trocar o arquivo", "Escolher arquivo", "Ampliar o laudo". Nos três iguais, `aria-label="Abrir a linha do tempo de Benício Pedrassi Ervedal"`. |
| 20 | 2 | 20 cena-t, guardado-t, pagina-inteira-t, sem-data-t; 30 cheia-t, vazia-t, essencial-t; 10 previa-t; 20 decidido-t; 50 observacao-t; todos exceto parte de 60 | Quem navega por títulos se perde: pula níveis, a ordem inverte, e o h1 de toda tela de tarefa é só "Benício". Não há região principal. | h1 seguido de h3 (20 cena-t, guardado-t, pagina-inteira-t, sem-data-t; 30 cheia-t com cinco h3). h3 antes de h2 (30 vazia-t, essencial-t). Só o h1 (10 previa-t, 20 decidido-t, 50 observacao-t). Em 07 conferir-t o item era h2: 20-conferir regrediu. Nenhum `<main>` fora de 60-entrar. | h2 para cada item e registro. h1 que diz a tarefa sem mudar o visual: `<h1><span class="r">Benício</span><span class="so-leitor">: conferir o laudo</span></h1>`. `<main>` em volta da lista. |
| 21 | 2 | 20-conferir: cena-t, pagina-inteira-t | O campo principal não diz a unidade ao leitor de tela, o botão desligado some da ordem de foco e, depois de "Guardar", nada é falado. No Android, alguns teclados decimais só têm ponto. | A unidade é um `span` fora do rótulo. `disabled` no "Confirmar página". Nenhuma região `aria-live`. Sem `enterkeyhint`. | Rótulo "Valor que está no laudo, em %". `aria-disabled="true"` e manter focável, com "Falta conferir 2". Ao guardar: `aria-live="polite"` com "Hemoglobina glicada guardada: 5,1 %. Próximo: GAMA GT", foco no título do próximo item. Aceitar "5.1" e "5,1"; `enterkeyhint="next"`; `autocomplete="off"`. |
| 22 | 2 | 20-conferir: todos com item aberto; 40-exames: lista-t | Nomes de exame longos não cabem e saem do cartão, porque o título não quebra. | `white-space: nowrap`. No item da conferência sobram 228 px ao lado de "17 de 17" (56 px): "Transaminase oxalacética (TGO)" tem 251 px; "TSH - Hormônio tireoestimulante", 254; "Volume corpuscular médio (VCM)", 261. No cartão de Exames, "Hemoglobina corpuscular média (HCM)" tem 307 px para 294. Esses exames estão nos laudos fictícios. | Tirar o `nowrap` dos dois títulos; `.item-topo { align-items: flex-start }`; o contador vai para a linha de cima do nome ("3 de 17", 15 px) quando não couber. |
| 23 | 2 | 30-linha-do-tempo: cheia-t; 07 inicio-t | Só o laudo novo tem botão. Nada indica que o Hemograma, a fonoaudiologia e os laudos antigos abrem (registro-t existe). | Cartões `.registro` sem link, sem botão e sem sublinhado. Em essencial-t há "Ver o documento"; em cheia-t não. | O cartão inteiro vira link (alvo de 100 px ou mais de altura) com uma linha "Abrir o registro" sublinhada em `var(--forte)` sobre branco (5,2 para 1). |
| 24 | 2 | 10-enviar: previa-t | Ela não consegue ver a página 2 antes de enviar, e o nome do paciente na prévia não se lê: a tela pede "Veja se é o laudo certo, de Benício", mas ela não tem como ver. | "Página 1 de 2" sem "Próxima página" (o computador tem). Prévia na escala 0,263: o cabeçalho "Paciente: Benício..." fica com cerca de 4,5 px. | "Página 1 de 2" e "Ver página 2" embaixo do papel (44 px). A prévia usa a mesma lupa da conferência, começando no alto, à esquerda, onde o laudo costuma ter o nome do paciente. |
| 25 | 2 | 30 cheia-t, vazia-t, essencial-t; 50 inicio-t, alerta-t, vazio-t | O topo grande ocupa 248 px fixos: 29% da maquete e cerca de 37% da página real no Safari. Na linha do tempo cabe um registro e meio. | Topo 248 + doca 80 = 328 px. Com cerca de 660 px úteis, sobram 332 para o conteúdo. | Ao rolar, o topo grande vira o topo curto de 84 px (o computador já faz isso em "muitas-c"). A constelação continua no topo grande, sem mudança. |
| 26 | 2 | 07 inicio-t; 30 cheia-t, registro-t; 30 essencial-t | "verificado" depois do nome parece dizer que o exame foi verificado, e está no masculino ao lado de "Dra.". | "Conferido por Dra. Iolanda Ferraz Quintal, verificado"; "informados por Taíssa Moreira Valente, não verificado". | "Conferido por Dra. Iolanda Ferraz Quintal (CRM conferido)". "Informados por Taíssa Moreira Valente (registro profissional ainda não conferido)". |
| 27 | 2 | 10, 20, 30, 40 (todo texto para a família) | "O leitor" pode ser lido como uma pessoa que lê o laudo do filho. A tela de primeiro uso diz "o sistema"; as outras, "o leitor". | vazia-t: "o sistema lê os valores"; cena-t: "O leitor leu", "O leitor não tem certeza". | "O sistema" em todo texto para a família. Frases na seção 9. |
| 28 | 2 | 20-conferir: decidido-t; 10-enviar: escolher-t | Ninguém diz à mãe quem vai ver o laudo, nem o que fazer se errar. "Depois disso, ela não muda" assusta quem tem medo de errar. | Nota: "Ao confirmar, a página entra na linha do tempo como conferida pela família e 16 valores vão para as curvas. Depois disso, ela não muda." Nenhuma tela de envio fala de quem vê. | Nota reescrita na seção 9, com quem vê (vem da lista de acessos), "A escola não vê exames" e "se achar um erro, você envia uma correção". |
| 29 | 2 | 20, 10, 30, 40, 50, 60: `.btn.fraco`, `.escolha`, `.arquivo` | Botões neutros parecem texto solto: a borda quase não aparece no papel branco. A mãe não percebe que "Não é exame", "Mudar" e "Ver" são botões. | Borda `--linha-campo` #C2CECD sobre branco: 1,61 para 1 (o mínimo para contorno de controle é 3 para 1). | Borda dos controles neutros `#7E9693` (3,15 para 1) ou `var(--tinta-2)` (7,5 para 1). As folhas podem manter a borda clara. |
| 30 | 2 | Todos os -t com doca | No app instalado, o botão da doca fica em cima da área do gesto de início do iPhone. E nada garante que o último item rola para cima da doca. | Botões da doca a 16 px do pé (y = 780 a 828). A área do gesto tem cerca de 34 px. A maquete corta o conteúdo em 844 px (em cheia-t, "Relatório de fonoaudiologia" fica atrás da doca). | Doca com `padding-bottom: env(safe-area-inset-bottom)`. Conteúdo com `padding-bottom: calc(96px + env(safe-area-inset-bottom))`. `viewport-fit=cover` na meta do viewport. |
| 31 | 2 | 50-escola: observacao-t | Texto com mais de 7 linhas some e não rola com o dedo. "Voltar sem guardar", no meio da tela, apaga o texto sem perguntar. | `.campo-texto textarea { height: 168px; overflow: hidden }` (7 linhas; o limite é 1.000 caracteres, cerca de 25 linhas). | `overflow-y: auto` e altura que cresce com o texto (`field-sizing: content`, mínimo 120 e máximo 320 px). Com texto, "Voltar sem guardar" pergunta: "Apagar a observação?". |
| 32 | 2 | 10-enviar: escolher-t | No iPhone, o PDF que o laboratório mandou pelo WhatsApp não aparece em "Escolher PDF" sem antes "Salvar em Arquivos". Muitas mães param aqui. | Fluxo do seletor de arquivo do iOS (observação de uso; não é medida da maquete). | Com o app instalado: receber o PDF por "Compartilhar" (Web Share Target). Uma linha em escolher-t: "O laudo está no WhatsApp? Toque nele, depois em Compartilhar e escolha Sanduleak." |
| 33 | 2 | Conjunto | Estados importantes para o telefone só existem no computador: queda de conexão ao guardar, falha no envio, nome que não confere, baixar com código, carregando, erro, sair. | Lista completa na seção 12. | Desenhar no telefone, por ordem: erro ao guardar, falha no envio, nome não confere, tela cheia do papel, código do dia, carregando e erro da linha do tempo, editar "Sobre a criança", sair e trocar de criança. |
| 34 | 2 | 30-linha-do-tempo: cheia-t | Com a linha do tempo cheia, a mãe não acha "Sobre a criança" no telefone, e é ela quem precisa atualizar o "Numa crise". | O cartão aparece em vazia-t e essencial-t; em cheia-t não. Com 50 registros por página, ficaria depois do último. | Linha fixa logo abaixo do topo: "Sobre a criança: atualizado em 20/11/2026" com "Abrir o cartão" (44 px). Ou o cartão como primeiro item do fio. |
| 35 | 2 | 40-exames: curva-t, ponto-t | A escala sem zero amplia diferenças pequenas: 5,0 para 5,4 parece um salto. A legenda é jargão. A mãe se assusta com o desenho, sem que nenhum texto interprete. | "Eixo de 4,6 a 5,8 %, sem começar em zero: pelo menos 20% em torno do valor do meio." | Legenda reescrita na seção 9 ("diferenças pequenas parecem grandes; os números exatos estão na tabela"). |
| 36 | 2 | 50-escola: inicio-t, alerta-t | Com um aviso novo, "Numa crise" desce e fica atrás da doca no Safari. É a informação que a professora busca no corredor. | alerta-t: "Numa crise" em y = 691 a 737; com cerca de 660 px úteis, a doca começa perto de y = 580. "Numa crise" é o terceiro item do cartão. | No cartão da escola, "Numa crise" vem primeiro; depois "O que acalma", "Comunicação", "Restrição alimentar". Topo grande encolhe ao rolar (item 25). |
| 37 | 2 | 50-escola (e 60 criancas-t) | A professora com mais de um aluno no sistema não tem como trocar de criança nem sair. | Nenhum quadro de escola tem menu, "Trocar de criança" ou "Sair"; no computador, o topo só mostra o nome da escola. | No topo grande, uma linha de 44 px à direita: "Trocar de criança". Menu da conta com "Sair". |
| 38 | 2 | 20-conferir: decidido-t, cena-t | A mãe não sabe que, até ela confirmar, ninguém vê os valores. Isso tira medo de "errar em público". | Nenhuma frase sobre isso no fluxo da mãe (a legenda de 30 pendente-c diz que o back esconde). | Nota curta embaixo do item da vez: "Até você confirmar, ninguém vê estes valores." |
| 39 | 1 | 07 inicio-t; 30 cheia-t | Dois botões principais na mesma tela: "Conferir 2 valores" (cheio) e "Enviar documento" (branco cheio na doca). | Regra "um botão principal por tela". Em 50 alerta-t, a doca já passa a contorno quando há outra ação principal. | Com laudo a conferir, "Enviar documento" da doca vira contorno (`.btn.sec`), como em alerta-t. |
| 40 | 1 | 07, 30, 50: topo grande | A constelação não diz ao leitor de tela quem está aceso; `aria-label` numa `div` sem papel é ignorado. | `<div class="cons" aria-label="Quem cuida">`. Aceso só por cor e pela estrela. | `role="group"` e, no rótulo aceso, texto escondido: "Família (você)". |
| 41 | 1 | 40-exames: lista-t | O nome falado do cartão repete tudo: "Colesterol total, Colesterol total: 151 em 11/04/2023...". | `<a>` com `h3` e `svg role="img"` com `aria-label` dentro. | `aria-label` no link ("Colesterol total, último valor 146 mg/dL em 12/08/2024") e `aria-hidden="true"` no `svg`. |
| 42 | 1 | 20-conferir: todos | Os dados fictícios se contradizem: o topo diz "página 1 de 1", o rodapé do laudo diz "Página 1 de 2". | Rodapé de `laudo01-p1.png`; `.doc p` de cena-t. | Acertar o texto do topo ou o laudo fictício. |
| 43 | 1 | 20-conferir: guardado-t | "Por enquanto" promete que o valor entra depois, contra a regra "não prometer que entra depois". | "Por enquanto este valor fica de fora da curva." | Frase da seção 9, sem "por enquanto". |
| 44 | 1 | 60-entrar: link-t, enviado-t | Explicações técnicas que a mãe não precisa. | "Só o toque vale: programas que abrem os links do e-mail sozinhos não entram por você." "Cada e-mail recebe no máximo 5 links por minuto." | "Toque em Entrar para continuar neste celular." A regra dos 5 links só aparece quando ela passar do limite. |
| 45 | 1 | 10-enviar: escolher-t, lendo-t | Palavras de sistema. | "Preparado para a leitura"; "PDF de até 50 MB"; "Até 100 páginas". | "Arquivo aberto"; "Laudo em PDF"; os limites só quando forem ultrapassados. |
| 46 | 1 | 40-exames: ponto-t | A folha do ponto se declara diálogo, mas não prende o foco e deixa o gráfico por baixo acessível. | `role="dialog"` sem `aria-modal` nem foco inicial. | `aria-modal="true"`, foco no título "17/10/2023", "Fechar" devolve o foco ao ponto. |

---

## 2. Alvos de toque abaixo de 44 px (medidos)

Todos os demais alvos dos 33 quadros têm 44 px ou mais nas duas medidas. Botões neutros ficam exatamente em 44; campos em 48; botões altos em 48. A menor distância entre dois alvos é 8 px (campo e "Guardar"); não há alvos encostados.

| Arquivo | Quadro | Alvo | Largura x altura | Posição (x, y) | Correção |
|---|---|---|---|---|---|
| 07-o-fio | inicio-t | link "Linha do tempo" (doca) | 104 x 33 | 16, 787,5 | `padding: 12px 0` (44 de altura), 15 px |
| 07-o-fio | inicio-t | link "Exames" (doca) | 53 x 33 | 136, 787,5 | idem; largura sobe para 57 |
| 30-linha-do-tempo | cheia-t | "Linha do tempo" / "Exames" | 104 x 33 / 53 x 33 | 16 e 136, 787,5 | idem |
| 30-linha-do-tempo | vazia-t | "Linha do tempo" / "Exames" | 104 x 33 / 53 x 33 | 96,5 e 240,5, 787,5 | idem |
| 40-exames | lista-t | "Linha do tempo" / "Exames" | 104,5 x 33 / 53 x 33 | 16 e 136,5, 787,5 | idem |
| 40-exames | curva-t | "Linha do tempo" / "Exames" | 104,5 x 33 / 53 x 33 | 16 e 136,5, 787,5 | idem |
| 40-exames | vazio-t | "Linha do tempo" / "Exames" | 104,5 x 33 / 53 x 33 | 16 e 136,5, 787,5 | idem |
| 40-exames | curva-t | pontos da curva (tocáveis, levam a ponto-t) | 10 x 10 (dois) e 14 x 14 (aceso) | 89 / 174 / 309, 69 a 109 | alvo invisível de 44 x 44 em cada ponto; linhas da tabela como botões de 44 |
| 40-exames | ponto-t | pontos da curva | 10 x 10 (dois) e 14 x 14 | idem | idem |

Os pontos das curvas pequenas de lista-t (10 x 10) não contam: o cartão inteiro é o link (326 x 118).

**Zona do polegar.** As ações principais estão na doca ou no meio da tela: bom. Ficam no alto, onde a mão sozinha não alcança: "Todos os exames" (y = 88, à esquerda), "Ampliar" (y = 263, dentro do papel) e "Ciente" (y = 392, aceitável). Não há nada essencial no canto de cima além de "Só dado fictício", que não é tocável.

---

## 3. Contraste (fórmula da WCAG)

| Par | Onde aparece no telefone | Contraste | Passa 4,5? |
|---|---|---|---|
| tinta de apoio #40595C sobre o campo #E5EBEB | `.meta`, `.depois`, `.nota`, "hoje", selo sobre o campo | 6,22 | sim |
| tinta de apoio #40595C sobre branco | `.meta`, selos, `dd`, rótulos | 7,50 | sim |
| tinta de apoio #40595C sobre Petróleo claro #E3F2EF | (base) | 6,50 | sim |
| luz de apoio #A9CFC8 sobre o escuro #0E2F33 | contexto do topo curto, "Só dado fictício", passos no céu | 8,45 | sim |
| luz de apoio #A9CFC8 sobre uma estrela do céu #1D4549 | texto que cai em cima de uma estrela | 6,22 | sim |
| luz terciária #7FB0A8 sobre o escuro | linhas da constelação; sem texto nos quadros de telefone | 5,89 | sim |
| luz terciária #7FB0A8 sobre uma estrela do céu #1D4549 | se um texto em luz-3 cair sobre uma estrela | 4,34 | **não** |
| Petróleo forte #147A6E sobre o campo #E5EBEB | **"Todos os exames" (40 curva-t, ponto-t)** | 4,31 | **não** |
| Petróleo forte #147A6E sobre branco | "verificado", botão de contorno, selo "Lendo" | 5,20 | sim |
| Petróleo forte #147A6E sobre Petróleo claro #E3F2EF | (evitar; no limite) | 4,51 | no limite |
| branco sobre Petróleo forte | botão principal, selo "Aguardando confirmação" | 5,20 | sim |
| texto do botão desligado #40595C sobre #D6DFDE | "Confirmar página", "Registrar", "Enviar para conferir" | 5,52 | sim |
| tinta #0E2F33 sobre Petróleo claro | selo "Conferido" | 12,36 | sim |
| placeholder #5E7477 sobre branco (20-conferir) | "dd/mm/aaaa" em sem-data-t | 4,95 | sim |
| placeholder sem regra, Chrome #757575 (10-enviar) | "dd/mm/aaaa" em sem-leitura-t | 4,61 | sim, por pouco |
| placeholder sem regra, Safari (cerca de #A9A9A9) | o mesmo, no iPhone | 2,35 | **não** |
| Petróleo #17877A sobre branco | (nenhum texto medido; a regra já proíbe) | 4,39 | não |
| borda de controle neutro #C2CECD sobre branco (contorno, mínimo 3) | `.btn.fraco`, `.escolha`, `.arquivo` | 1,61 | **não** (mínimo 3 para contorno) |
| borda #C2CECD sobre o campo | folhas | 1,34 | (folha não é controle) |
| proposta de borda #7E9693 sobre branco | controles neutros | 3,15 | sim para contorno |

---

## 4. Textos pequenos

**Abaixo de 14 px** (medidos):

| Tamanho | Texto | Onde |
|---|---|---|
| 12 px | "Só dado fictício" (`.ficticio`, entrelinha 12) | todos os quadros |
| 13 px | selos: "Aguardando confirmação", "Enviado pela família", "Conferido", "Registro à mão", "Lendo", "Informado pela família" | 07, 10, 20, 30, 50 |
| 13 px | constelação: "Família", "Saúde", "Escola" | 07, 30, 50 (topo grande) |
| 13 px | linha de contexto do topo curto: "Laudo Quelvara, coleta 19/03/2024, página 1 de 1", "Novo documento", "Exames, só valores conferidos", "Nova observação da escola" | 07, 10, 20, 30 registro-t, 40, 50 observacao-t |
| 13 px | **rótulo do campo principal: "Valor que está no laudo", "Data que está no laudo"** | 07 conferir-t; 20 cena-t, pagina-inteira-t, sem-data-t |
| 13 px | "O leitor leu", "Referência impressa", "1 de 2", "3 de 17" | 07, 20 |
| 13 px | segunda linha dos itens recolhidos: "Nome não reconhecido", "O leitor tinha lido 51 %", "Igual ao que o leitor leu", "O leitor não reconheceu o nome" | 07, 20 |
| 13 px | dica do campo: "A data que está no papel. Num laudo, a da coleta." | 10 sem-leitura-t |
| 13 px | "4 com mais de um valor, em ordem alfabética", "2023", "2024", valores das curvas pequenas, unidades, datas dos cartões, "Sem curva até chegar o segundo" | 40 lista-t |
| 13 px | "último valor", laboratório, "Referência impressa no laudo: 4,0 - 5,6", datas e marcas do gráfico, legenda da escala | 40 curva-t, ponto-t |
| 13 px | **tabela equivalente ao gráfico (cabeçalho e células)** | 40 curva-t |
| 13 px | "em 20/11/2026" | 50 inicio-t, alerta-t |
| 13 px | "Pede o código do dia." | 30 registro-t |
| 13 px | "Prova de conceito. Pessoas, crianças e documentos daqui são fictícios: não use dado real." | 60 entrar-t |
| 13 px | "1,2 MB" | 60 criar-t |
| cerca de 5 px | **o texto do laudo dentro da faixa do papel** (algarismo de 3,6 px) | 07, 10, 20, 30 |

**Texto de corpo abaixo de 16 px** (o que a pessoa precisa ler para agir):

| Tamanho | Papel | Exemplos |
|---|---|---|
| 15 px | motivo da conferência | "O leitor não tem certeza deste número. Confira no laudo." |
| 15 px | texto de etapa e de tarefa | recusa-t, sem-leitura-t, todas as folhas de 60-entrar |
| 15 px | "Sobre a criança" na linha do tempo (`dd`) | 30 essencial-t (na escola o `dd` tem 17 px: bom) |
| 15 px | resumo da página confirmada | 20 confirmado-t |
| 14 px | nota antes de confirmar | 20 decidido-t: "Ao confirmar, a página entra..." |
| 14 px | "Pode sair desta tela..." | 10 lendo-t |
| 14 px | "Depois de enviar...", "Veja se é o laudo certo, de Benício." | 10 escolher-t, previa-t |
| 14 px | referência impressa na página inteira | 20 pagina-inteira-t |
| 14 px | aviso de que a observação não se apaga | 50 observacao-t |

**Entrelinha e linha.** Entrelinha boa (1,4 a 1,5) em quase tudo. Exceções: selo e "Só dado fictício" têm entrelinha 1 (13/13 e 12/12); se quebrarem, as linhas encostam. A coluna útil tem 292 px dentro das folhas (cerca de 40 a 45 caracteres por linha em 15 px), o que é curto e confortável. A margem de 48 px do fio à esquerda custa 12% da largura (item cosmético; não mexer agora).

**Quebras.** "Benício Pedrassi Ervedal" quebra em duas linhas no topo grande (34 px de entrelinha: bom). "Teodoro Ambrisel Corvanha" quebra em criancas-t sem cortar. Nomes de exame com `nowrap` estouram (item 22). "Laboratório Quelvara de Análises Clínicas" quebra bem na tabela.

**Números.** Os números grandes (51 %, 156 mg/dL, 5,4 %) estão em Redonda 40 a 44 px, com algarismos de mesma largura: ótimos, inclusive filmados. O número digitado no campo tem 18 px: legível filmado de perto.

**O que fica ilegível filmado:** o laudo na faixa (5 px), "1 de 2" (13), "O leitor leu" (13), o rótulo do campo (13), selos (13), "Faltam 2 decisões" (14), a linha de contexto do topo (13) e "Só dado fictício" (12).

---

## 5. A conferência no telefone (20-conferir), respostas diretas

**O valor está no recorte?**
- Item 1, HbA1c, na cena: está na faixa de 220 px (linha a cerca de 127 a 142 px do alto da faixa), mas com algarismo de 3,6 px. Está lá e não se lê.
- Item 2, GAMA GT: não está. A linha fica cerca de 25 px abaixo do corte.
- Página inteira (faixa curta de 150 px): só Glicose e HbA1c aparecem. O item da vez, Colesterol total, fica cortado no meio da linha; os itens 4 a 17 não aparecem.
- Data da coleta (sem-data-t): está no recorte, a cerca de 72 px do alto da faixa, ilegível.

**"Ampliar" abre o quê?** No telefone, nada desenhado. Pelas legendas de 10 e 30, abriria "a página inteira em tela cheia". Não se sabe como ela volta nem se o "5,1" digitado continua. Além disso, o botão fica por cima do papel: na faixa de 220 px cobre a coluna "Valores de referência" de HDL, LDL e Triglicerídeos; na faixa de 150 px cobre exatamente a referência da glicose e da HbA1c (no original, x = 815 a 1165 e y = 342 a 499). Isso contradiz a regra escrita em 10-enviar: "Os controles ficam embaixo do papel, nunca em cima."

**Tamanho do texto do laudo na faixa:** cerca de 5 px (algarismo de 3,6 px). Para ler sem esforço no telefone, o algarismo precisa de 10 a 12 px, ou seja, a página com cerca de 0,8 a 0,9 do tamanho original (de 1000 a 1100 px de largura).

**Teclado:** `inputmode="decimal"` está certo. No iPhone em português abre o teclado com vírgula, sem tecla de enviar; por isso "Guardar" ao lado do campo é a escolha certa. No Android o teclado decimal mostra vírgula ou ponto conforme o teclado instalado, e alguns só mostram ponto: o campo precisa aceitar os dois. A data usa `inputmode="numeric"` sem barra (item 2).

**Com o teclado aberto** (simulação com 470 px úteis, em `d3/teclado-cena.png` e `d3/teclado-inteira.png`):
- Cena (item 1): sobram a faixa quase inteira (ilegível), o nome do exame, "51 %", o motivo, o campo e "Guardar". "Não é exame" e a doca ("Confirmar página") somem atrás do teclado.
- Página inteira (item 3): da faixa sobram cerca de 35 px, porque os itens já decididos empurram tudo para baixo. A legenda diz que a faixa "fica presa no alto", mas nenhum estilo faz isso.

**Com 17 itens:** ver item 12. Os decididos se empilham, o item da vez desce, e nada diz que ela pode parar.

### Proposta para a faixa do laudo (dentro das regras: nada marcado no papel)

1. **Lupa no lugar do recorte reduzido.** A faixa vira uma janela de 390 x 200 px sobre a página em escala de leitura (cerca de 0,85: a página fica com cerca de 1050 px de largura e o algarismo com cerca de 11 px). A janela abre sempre no mesmo lugar, o alto à esquerda da página, igual para todo laudo. Não é apontar a linha: é a mesma posição inicial para qualquer item.
2. **A mãe move o papel.** Um dedo arrasta em qualquer direção dentro da janela; a pinça amplia de 0,5 a 2; um toque duplo alterna "página inteira na largura" e "tamanho de leitura". Embaixo do papel, nunca em cima, uma linha de 44 px: "Página 1 de 1", "Mais perto", "Mais longe", "Tela cheia". Os botões de mais perto e mais longe servem a quem não faz pinça (WCAG 2.5.1).
3. **A posição é lembrada.** Ao guardar um item, o papel fica onde ela deixou. Na página inteira em dúvida, os itens vêm na ordem do laudo, de cima para baixo, então o próximo costuma estar logo abaixo e ela arrasta um pouco. A posição vem da mão dela, não do sistema: continua dentro da regra D18.
4. **A janela fica presa no alto ao rolar**, com o topo curto encolhendo para 0. Com o teclado aberto, cabem a janela (160 px), o nome do exame, "O sistema leu 51 %", o campo e "Guardar" (cerca de 200 px) nos cerca de 470 px que sobram. Os itens decididos recolhem numa linha só para não empurrar a janela.
5. **Tela cheia com o campo preso embaixo.** "Tela cheia" abre o papel por cima da conferência, ocupando a tela. Girar o telefone é permitido: deitado, a página fica com 844 px de largura e o algarismo com cerca de 9 px, sem pinça. Embaixo, uma barra presa com o mesmo campo "Valor que está no laudo", a unidade e "Guardar", com o que ela já digitou. "Voltar à conferência" em cima, à esquerda, com 44 px. O voltar do sistema fecha só a tela cheia. A posição em que ela deixou o papel na tela cheia volta para a janela.
6. **Sem nada desenhado no papel**: nenhuma linha, realce, seta ou recorte da linha do item. "Ampliar" sai de cima do papel.
7. **Para o leitor de tela:** a janela é uma região rolável (`role="region"`, `aria-label="Página 1 do laudo. Arraste para ler."`, `tabindex="0"`, setas do teclado movem 40 px).
8. **Para o vídeo:** a cena gravada mostra a lupa já arrastada pela mãe até a linha da HbA1c, com "5,1 %" legível no papel e "51 %" na folha.

---

## 6. Doca, teclado e barras do sistema

- **O que a doca cobre:** em cheia-t, a lista rola por trás dela (desenho intencional). Em essencial-t, cobre "O que acalma" e "Numa crise" (y = 753 a 858) e empurra "Restrição alimentar" para fora. Em alerta-t (escola), cobre "Restrição alimentar" (y = 777 a 823). Em criar-t, cobre "PDF, JPG ou PNG, até 10 MB cada." (intencional, segundo o estilo). Com cerca de 660 px úteis no Safari, a doca começa perto de y = 580 e cobre bem mais: "Numa crise" em alerta-t (y = 691) e "Não é exame" em cena-t (y = 579).
- **A navegação cabe?** Cabe em 14 px, com links de 33 px de altura. Com links de 44 px em 15 px e `gap` de 12, ainda cabe (384 px de 390). Em 16 px não cabe ao lado de "Enviar documento".
- **Tela de tarefa sem navegação: como volta?** Só lendo-t tem "Voltar à linha do tempo" (na doca). 10 escolher-t, previa-t, recusa-t, sem-leitura-t e todo o 20-conferir não têm "Voltar" (item 5). registro-t (30) tem "Voltar" na doca, com 48 x 45 px: bom modelo.
- **Teclado aberto:** a doca fica atrás do teclado. Na conferência isso é aceitável, porque "Guardar" está ao lado do campo. Em sem-leitura-t, depois de digitar a data, ela precisa fechar o teclado para achar "Registrar": usar `enterkeyhint="done"` e, no iPhone, onde o teclado numérico não tem tecla de enviar, deixar "Registrar" logo abaixo do campo, além da doca.
- **Área segura:** item 30.

---

## 7. Leitor de tela

- **Ordem de títulos:** item 20 (h1 seguido de h3 em quatro quadros de 20 e em 30 cheia-t; h3 antes de h2 em 30 vazia-t e essencial-t; quadros só com o h1).
- **Campos sem rótulo:** todos os `input` e `textarea` têm rótulo ligado por `for`, menos os seletores de arquivo de 60 criar-t ("Documento da criança" e "Documento seu" são `<p>`, e "Escolher" e "Trocar" não dizem de qual documento). Correção: `aria-describedby` apontando para o `<p>` do documento, ou texto visível "Escolher arquivo do seu documento".
- **Botões vagos:** item 19.
- **Imagens:** o papel tem `alt` útil ("Alto da página 1 do laudo do Laboratório Quelvara, como foi enviado"), mas quem não enxerga não consegue conferir: o conteúdo do laudo não existe em texto. Limitação a declarar, não a esconder.
- **Decoração:** pipa, estrelas, linhas da constelação e o caminho do fio estão com `aria-hidden="true"`: certo. Os `.ponto` são `span` vazios, ignorados pelo leitor: certo. A lista `<ol>` da conferência mistura papel, item e linha "15 valores" como itens de lista ("lista, 4 itens"): ruído pequeno.
- **Ordem do DOM e ordem visual:** coincidem em todos os quadros (topo, lista, doca). Em ponto-t, a folha do ponto está no fim do DOM e precisa receber o foco ao abrir (item 46).
- **Idioma:** `lang="pt-BR"` em todos os arquivos: certo. Unidades como "mg/dL" e "UI/L" são lidas letra por letra; aceitável.
- **Marcos:** sem `<main>` fora de 60-entrar; em registro-t há um `<nav aria-label="Voltar">` com um link só (um marco que não precisa existir).
- **Estado do botão e avisos falados:** item 21.

---

## 8. Movimento (fio.css, fio.js, base.css)

- **Quem pede menos movimento vê tudo completo?** Sim. `fio.js` põe `html.parado` quando há `prefers-reduced-motion` ou `?still=1`; `base.css` desliga toda animação; `fio.css` mostra o fio inteiro e pinta a estrela do selo de branco; o nome não fica desfocado. Sem JavaScript o fio também aparece inteiro. Único risco: se o script falhar depois de pôr `html.js` e antes de pôr `.fio-ok`, o fio fica invisível (regra `visibility: hidden`). Pôr um tempo-limite que acrescente `.fio-ok` em 3 s.
- **O que repete sem fim:** o céu andando (`sl-deriva`, 90 s), o anel do ponto aceso (`sl-aceso`, 3,6 s, escala até 2,6) e o brilho da estrela do selo (`sl-brilho`, 3,6 s, com escala 1,2). Em 07 inicio-t e 30 cheia-t os três rodam juntos, contra a regra do próprio sistema ("uma coisa de cada vez").
- **Há como parar?** Só pela configuração do sistema. Correção no item 9.
- **O que está bem:** o fio desce uma vez (1,8 s) e para; o nome entra em foco uma vez; a curva desenha uma vez.

---

## 9. Linguagem para a mãe: frases reescritas

| Onde | Hoje | Proposta |
|---|---|---|
| 20 cena-t, motivo | "O leitor não tem certeza deste número. Confira no laudo." | "A leitura deste número ficou em dúvida. Olhe no papel e escreva o número que está lá." |
| 20 cena-t, rótulo | "O leitor leu" | "O sistema leu" |
| 20 cena-t, rótulo do campo | "Valor que está no laudo" (13 px) | "Número que está no papel, em %" (16 px) |
| 20 pagina-inteira-t, motivo | "O leitor não tem certeza desta página. Confira no laudo." | "A foto desta página ficou difícil de ler. Olhe no papel e escreva o número de cada exame." |
| 20, botão | "Não é exame" | "Não é resultado de exame" |
| 20 guardado-t, motivo | "O leitor não reconheceu o nome deste exame. Por enquanto este valor fica de fora da curva." | "O sistema não conhece o nome deste exame. O valor fica no laudo guardado, mas não entra nos gráficos." |
| 20 guardado-t, botão | "Deixar de fora da curva" | "Deixar fora dos gráficos" |
| 20 decidido-t, linha | "GAMA GT: fora da curva" / "O leitor não reconheceu o nome" | "GAMA GT: não vai para os gráficos" / "O sistema não conhece este nome" |
| 20, linha recolhida | "15 valores lidos sem dúvida" + "Ver" | "Outros 15 valores lidos" + "Ver os 15" |
| 20, doca | "Confirmar página" / "Faltam 2 decisões" | "Confirmar o laudo" / "Falta conferir 2" (em laudo de várias páginas: "Confirmar a página 1") |
| 20 decidido-t, nota | "Ao confirmar, a página entra na linha do tempo como conferida pela família e 16 valores vão para as curvas. Depois disso, ela não muda." | "Ao confirmar, o laudo entra na linha do tempo como conferido por você, e 16 valores vão para os gráficos. Quem vê: você e Dra. Iolanda Ferraz Quintal. A escola não vê exames. Depois não dá para editar; se achar um erro, você envia uma correção." (os nomes vêm da lista de acessos) |
| 20 confirmado-t | "16 valores entraram nas curvas" | "16 valores foram para os gráficos de exames" |
| 07 e 30, selo para quem enviou | "Aguardando confirmação" | "Falta você conferir" (para os outros: "A família ainda vai conferir") |
| 30, selo | "Registro à mão" | "Sem valores lidos" |
| 07 e 30, autoria | "Conferido por Dra. Iolanda Ferraz Quintal, verificado" | "Conferido por Dra. Iolanda Ferraz Quintal (CRM conferido)" |
| 30, autoria | "informados por Taíssa Moreira Valente, não verificado" | "informados por Taíssa Moreira Valente (registro profissional ainda não conferido)" |
| 10 escolher-t | "Depois de enviar, o leitor lê página por página e você confere só o que ficar em dúvida." | "Depois de enviar, o sistema lê o laudo e mostra só os números que precisam da sua conferência. Até você confirmar, ninguém vê esses números." |
| 10 lendo-t | "Pode sair desta tela. A leitura segue com o telefone fechado, e o laudo já aparece na linha do tempo." | "Pode fechar o telefone. A leitura continua sozinha. Quando acabar, o laudo aparece na linha do tempo com o botão Conferir." |
| 10 lendo-t, passo | "Preparado para a leitura" | "Arquivo aberto" |
| 10 recusa-t | "O arquivo enviado foi apagado." | "Por segurança, apagamos a cópia que chegou aqui. O arquivo no seu telefone continua com você." |
| 10 sem-leitura-t | "O leitor não conseguiu ler" / "O documento fica guardado, sem valores de exame. Para ele aparecer na linha do tempo, diga o tipo e a data." | "O sistema não conseguiu ler este documento" / "Ele fica guardado, mas sem números de exame. Escreva o tipo e a data para ele aparecer na linha do tempo." |
| 40 curva-t, legenda | "Eixo de 4,6 a 5,8 %, sem começar em zero: pelo menos 20% em torno do valor do meio." | "A régua do gráfico vai de 4,6 a 5,8 % e não começa no zero. Por isso, diferenças pequenas parecem grandes. Os números exatos estão na tabela." |
| 40 lista-t | "Sem curva até chegar o segundo" | "O gráfico aparece quando chegar o segundo resultado" |
| 30 registro-t | "Pede o código do dia." | "Para baixar, mandamos um código por SMS." |
| 50 inicio-t | "1 aviso ativo, já com ciente" | "1 aviso da família, que você já leu" |
| 60 criar-t | "Documentos do vínculo" / "O time confere o vínculo com eles e depois os apaga." | "Documentos que mostram que você é responsável" / "Uma pessoa do time confere se você é responsável pela criança e depois apaga os documentos." |
| 60 aguardando-t | "O time está conferindo o vínculo" / "Não mandamos aviso: entre de novo para ver." | "Estamos conferindo os seus documentos" / "Avisamos por e-mail quando acabar." (depende do back) |
| 60 link-t | "Toque em Entrar para continuar aqui. Só o toque vale: programas que abrem os links do e-mail sozinhos não entram por você." | "Toque em Entrar para continuar neste celular." |

**O que ela precisa entender, e quando:**
- Quem vê o laudo: hoje não é dito em lugar nenhum do fluxo da mãe. Dizer na nota antes de confirmar (decidido-t) e numa linha em escolher-t.
- O que entra no gráfico: dito em decidido-t e em confirmado-t (certo), mas com a palavra "curvas".
- Que nada fica visível antes de ela confirmar: não é dito. Dizer em escolher-t e embaixo do item da vez.
- Que ela pode parar e voltar: não é dito. Dizer na página inteira.

---

## 10. Fluxo da mãe no telefone, de ponta a ponta

| Passo | Quadro | O que funciona | Onde ela desiste |
|---|---|---|---|
| 1. Abre a linha do tempo e toca em "Enviar documento" | 30 cheia-t | Botão na doca, na zona do polegar | Link de navegação com 33 px (item 14) |
| 2. Escolhe como enviar | 10 escolher-t | Dois botões grandes na doca | **"Fotografar" é o principal e não funciona** (item 11). **O PDF está no WhatsApp** e não aparece no seletor do iPhone (item 32) |
| 3. Vê antes de enviar | 10 previa-t | O papel aparece antes de sair do aparelho | Não vê a página 2; o nome do paciente não se lê (item 24) |
| 4. Espera a leitura | 10 lendo-t | Diz que pode sair | Sai e, se o arquivo for recusado, o laudo some sem aviso (item 6). Não há aviso de quando acaba |
| 5. Volta e toca em "Conferir 2 valores" | 30 cheia-t | Botão claro, com o número de valores | Precisa lembrar de voltar sozinha |
| 6. Confere | 20 cena-t | Número lido grande, campo com teclado decimal, "Guardar" ao lado | **O papel não se lê (item 1); o valor muitas vezes não está no recorte (item 3); "Ampliar" não existe (item 4).** Com 17 itens, desiste no meio (item 12). Data sem barra (item 2) |
| 7. Confirma | 20 decidido-t | Botão ligado na doca, frase sobre o que entra | Medo de "não muda depois" sem saber como corrigir (item 28) |
| 8. Vê o resultado | 20 confirmado-t | Resumo do que entrou e do que ficou de fora; "Ver na linha do tempo" | "Fora da curva" lido como alterado (item 8) |
| 9. Vê na linha do tempo e nos exames | 30, 40 | Cartão conferido; curvas com tabela | Não consegue tocar num ponto (item 7) |

Pontos de desistência mais prováveis, em ordem: conferir com o papel ilegível (6), achar o PDF no telefone (2), esperar a leitura sem saber quando volta (4).

---

## 11. Escola no telefone (50-escola)

- **A professora lê o que fazer numa crise sem rolar?** Em inicio-t, sim: "Numa crise" está em y = 486 a 557, acima da doca mesmo com cerca de 660 px úteis no Safari. Em alerta-t (com aviso novo da família), não: "Numa crise" desce para y = 691 a 737, atrás da doca no Safari, e "Restrição alimentar" fica atrás da doca até na maquete.
- **O cartão cabe?** Em inicio-t cabe inteiro na maquete (y = 264 a 630). No Safari, "Restrição alimentar" (y = 572) fica atrás da doca.
- **O que a doca esconde:** "Restrição alimentar" em alerta-t; com as barras do navegador, também "1 aviso ativo" e "2 observações" em inicio-t.
- **Correções:** "Numa crise" como primeiro item do cartão da escola; topo grande encolhendo ao rolar; "Ver" com texto completo ("Ver o aviso", "Ver as 2 observações"); "Trocar de criança" (item 37); na observação, campo de texto que rola e cresce (item 31). O que já está bom: "Nova observação" na doca, com largura toda; "Ciente" grande; texto do cartão em 17 px; escolhas de tema com 142 x 44 px.

---

## 12. Estados que só existem no computador e fazem falta no telefone

| Estado (quadro do computador) | Por que faz falta no telefone |
|---|---|
| Papel ampliado (nenhum quadro, nem no computador) | É a única forma de ler o laudo no telefone |
| 20 erro-c: a decisão não foi guardada (conexão caiu) | No telefone, a rede cai muito mais |
| 20 nome-c: o nome no laudo não confere | A mãe com mais de um filho envia o laudo do irmão |
| 20 aberto-c: os 15 valores abertos, corrigir um | Ela pode notar um erro num valor aceito |
| 10 falha-c: o leitor não recebeu o envio | Envio pela rede do celular falha |
| 10 demorando-c: leitura parada há 6 minutos | Ela volta e encontra "Lendo" para sempre |
| 10 lido-c: leitura sem nenhuma dúvida | Ela precisa confirmar mesmo assim, e a tela não existe no telefone |
| 10 recusa-c: arquivo grande demais (antes de enviar) | Foto ou PDF escaneado no telefone passa de 50 MB |
| 40 baixar-c, baixar-erro-c, baixar-travado-c: código do dia | O SMS chega no próprio telefone; "Baixar" existe em ponto-t e registro-t |
| 40 aguardando-c: laudo novo aguardando, na curva | Ela abre Exames logo depois de enviar |
| 30 familia-c: "Atualizar" o cartão "Sobre a criança"; baixar a linha do tempo | O cartão some no telefone com a lista cheia (item 34) |
| 30 carregando-c, erro-c | Rede lenta é a regra no telefone |
| 30 muitas-c: histórico longo e topo que encolhe | Define o comportamento do topo grande ao rolar (item 25) |
| 30 manual-c: registro à mão aberto | A mãe abre o registro da fono |
| 50 ciente-c, guardada-c, limite-c, falhou-c | A professora precisa ver que o "Ciente" e a observação entraram, ou por que não |
| 60 codigo-erro-c, recusado-c, sair-c, uma-c | Código errado é digitado no telefone; sair de um telefone emprestado |

---

## 13. O que eu mudaria primeiro

1. **Lupa no papel da conferência** (seção 5), com tela cheia e campo preso embaixo, sem nada por cima do papel. Resolve os itens 1, 3, 4 e 10.
2. **Data com máscara** que põe as barras sozinha, nos três campos de data (item 2).
3. **"Voltar" em toda tela de tarefa do telefone**, com o voltar do sistema protegendo o que foi digitado (item 5).
4. **Recusa que não some**: o envio recusado fica visível para quem enviou, e lendo-t deixa de prometer (item 6).
5. **Palavras**: "fora da curva" vira "fora dos gráficos", "o leitor" vira "o sistema", e a nota antes de confirmar diz quem vê e como corrigir (itens 8, 27, 28).
6. **Movimento com fim**: pulso e brilho param depois de poucas vezes, o céu fica parado no telefone, e uma chave na conta desliga tudo (item 9).
7. **Alvos de toque**: linhas da tabela da curva como botões, pontos com 44 px de alvo, navegação da doca com 44 px (itens 7 e 14).
8. **Tamanhos mínimos**: corpo com 16 px, rótulo do campo com 16, nada abaixo de 13; "Todos os exames" em tinta; placeholder definido em `fio.css`; borda de controle neutro com 3 para 1 (itens 15, 16, 17, 18, 29).
9. **Página inteira sem castigo**: decididos numa linha só, "Guardar" segue para o próximo mantendo o papel e o teclado, e a frase "Pode parar e continuar depois" (item 12).
10. **Envio que funciona hoje**: "Fotografar" fora até funcionar; receber o PDF do WhatsApp por Compartilhar (itens 11 e 32).
