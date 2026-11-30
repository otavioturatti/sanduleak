# Maquetes do aplicativo: o sistema do fio

Em 28/11/2026 o Arthur escolheu a ideia 1, "O fio", de `06-cinco-ideias.html`, como base de todas as telas, e pediu três mudanças: cantos pequenos no lugar das pílulas ("tirar o AI slop"), um campo de trabalho menos estranho e uma estrela com brilho no selo "Aguardando confirmação" (depois ele trocou a estrela pelo ponto do fio). O efeito da linha da pipa, na linha do tempo e na conferência, ele achou perfeito: não muda.

Nenhuma tela recebe código antes de a maquete dela ser aprovada por ele.

## Arquivos

| Arquivo | O que é |
|---|---|
| `ideias/base.css` | Fontes, cores da marca, marca como máscara na cor do texto (`.pipa`, `.estrela`, `.marca-palavra`...), céu (`.ceu-fundo`, `.ceu-anda`), quadros. Gerada por `ideias/gerar-base.py`; não editar à mão. |
| `fio.css` | O sistema: campo, cantos, botões, campo de texto, selos, folha, papel, topo, navegação, constelação, o fio em fluxo, item da conferência, doca. |
| `ceu.css` | O céu: estrelas pequenas em três profundidades. Gerado por `geradores/gerar-ceu.py`; entra por `fio.css`. |
| `fio.js` | Apoio das maquetes: `?tela=`, `?still=1`, `?fundo=`, e a medida dos trechos do fio para a ponta descer de uma vez. |
| `07-o-fio.html` | As quatro telas de referência. É o modelo de marcação: copie daqui. |
| `00-sistema.html` | A folha do sistema: cores, cantos, letras, peças e estados. |
| `10-enviar`, `20-conferir`, `30-linha-do-tempo`, `40-exames`, `50-escola`, `60-entrar` | Uma maquete por fluxo, com todos os estados. |
| `capturar.py` | Captura cada quadro de uma maquete no tamanho exato. |
| `09-revisao.html`, `revisao/` | A revisão de 28/11: relatórios, a triagem (`diretrizes.md`) e o que o Arthur decidiu (`rodada-2.md`). |
| `ideias/LEIA.md` | Os dados fictícios e as regras decididas. Vale inteiro, menos o que este arquivo muda. |

## Como montar uma maquete

1. Cabeçalho do arquivo, nesta ordem: `ideias/base.css`, `fio.css`, `fio.js`, e um `<style>` com o arranjo próprio da tela, escopado por uma classe da tela (como `.lt`, `.cf` em `07-o-fio.html`).
2. Um quadro por estado: `<section class="quadro" data-tela="codigo"><p class="legenda">...</p><div class="tela c ...">` (computador, 1440 x 900) ou `<div class="tela t ...">` (telefone, 390 x 844). O código termina em `-c` ou `-t`. A legenda diz o estado e quem está usando.
3. Dentro da tela, conteúdo em fluxo. Posição absoluta só no topo escuro (pipa, nome, constelação), no papel do laudo no computador e na doca.
4. Capturar e olhar, sempre parado: `python -I web/maquetes/capturar.py web/maquetes/<arquivo>.html <pasta> --parado`. Corrigir o que a captura mostrar (texto cortado, sobreposição, linha que quebrou, coisa fora do quadro) e capturar de novo. Não entregar sem ter olhado todos os quadros.

## O fio (a espinha de toda tela)

- Sai da ponta da pipa, no topo escuro, e desce ligando o que a tela tem. Para antes de tocar em cada ponto. Marcador é o ponto do fio, nunca estrela.
- Entrada: um `<svg class="fio-entrada">` do tamanho da tela, com o mesmo caminho duas vezes, recortado no escuro (`.no-escuro`) e no claro (`.no-claro`), terminando exatamente no alto da lista. Os quatro de `07-o-fio.html` cobrem os quatro topos; se mudar a altura do topo ou o x do fio, refaça as contas do caminho e dos recortes.
- Lista: `<ol class="fio" style="--fio-x: ...">` com `<li class="fio-item">`. `--fio-x` é a distância do fio à borda esquerda da lista (pode ser negativa). `--py` é a altura do ponto dentro do item: o meio da linha do título. `--entre` é o vão entre itens.
- Classes do item: `aceso` (pede atenção: ponto maior com anel; um só por tela, com `<span class="ponto pulsa">`), `futuro` (ponto vazado: o que ainda vai acontecer, como "Confirmar página" enquanto está desligado), `sem-ponto` (o fio passa direto), `fim` (o fio acaba aqui). `.fio.continua` faz o fio seguir para baixo da tela.
- Numa curva de exame, a linha da curva é o próprio fio: mesmo traço, parando antes de cada ponto.

## Topos e navegação

As maquetes são desenhadas em 1440. No aplicativo, desde 29/11/2026, tudo o que não é fundo fica num quadro de até 1440 px, centrado: o céu do topo, o campo e o céu inteiro vão de ponta a ponta, e numa janela mais larga crescem só as margens de fora, iguais dos dois lados. As coordenadas abaixo contam do canto do quadro. O corpo de cada tela termina a 40 px da borda do quadro, a mesma borda do texto da conta no topo.

- **Topo grande** (a casa da criança: linha do tempo e tela da escola): 176 px no computador e no telefone (decisão do Arthur no fim de 28/11; antes era 280 e 248). Palavra da marca, navegação, "Só dado fictício", quem usa, pipa, nome em Redonda entrando em foco (`.em-foco`), constelação de quem cuida com a estrela de quem usa acesa.
  - Computador (x, y a partir do canto do quadro): marca em (48, 22), 18 de altura; na mesma linha, à direita, a navegação e a conta juntas (desde 29/11/2026; antes a navegação ficava em x = 190), controles de 40 px com o meio em y = 31 e o texto da última saída a 40 da direita; pipa em (74,4; 52), 92 de altura, centrada debaixo da palavra da marca, no mesmo eixo vertical (como no logotipo vertical, decisão do Arthur de 29/11/2026); nome em (168, 50), Redonda 40/46; idade em (168, 100), 16/22; "Enviar documento" em (168, 130), botão de 36 px de altura. Constelação: a caixa de 440 x 200 com `scale: .7` e `transform-origin: 0 0`, em (1040, 42); rótulos em 20 e 19 px (14 e 13,3 px na tela), com a linha de baixo sem quebra; a estrela de cima fica 9 px abaixo da conta e o rótulo mais baixo termina em y = 171. A frase do filtro fica à esquerda dela, a 460 px da direita, em y = 140. Fio: da ponta da pipa (100,8; 144) até a vertical x = 168, cruzando o pé do topo em y = 176. Na escola, sem idade nem botão, o nome fica em y = 72 e o fio vai à vertical x = 140.
  - Janela baixa do computador (menos de 704 px de altura): o topo grande tem 152 px. A pipa, com 80 de altura, continua no eixo da palavra; o nome em y = 44, com 34/40; a idade em y = 86; "Enviar documento" em y = 110; a constelação a 0,6 em y = 42, com os rótulos em 22 px (13 na tela); o fio cruza o pé em y = 152. O encolhido continua com 108.
  - Telefone: marca em (16, 18), 16 de altura; conta a 6 da direita, y = 4 (o meio em y = 26, o mesmo em toda tela do telefone); pipa em (44,6; 48), 64 de altura, no eixo da palavra; nome em (94, 44), Redonda 24/28, até duas linhas, com a idade (15/20) ao lado do nome se couber e na linha de baixo se não couber; constelação numa linha de 64 px em (92, 108). Fio: da ponta da pipa (62,9; 112) até x = 28. Na escola o nome fica em y = 50 e o rótulo da estrela acesa vai numa linha só ("Escola, você").
- **Topo curto** (todas as outras): 108 px no computador, 84 px no telefone. Pipa pequena em cima do fio, nome da criança em Redonda e uma linha de contexto. Sem a palavra da marca: a pipa é a marca. Em tela de seção (Exames, Escola), a navegação vai à direita, antes de "Só dado fictício", na mesma linha e no mesmo lugar do topo grande (o meio em y = 31). Em tela de tarefa (enviar e conferir), no lugar da navegação vai "Voltar à linha do tempo", em (40, 9), com o meio na mesma linha de y = 31 de "Só dado fictício" (antes ficava em y = 32).
- **Navegação** (`.nav`): abas de texto, sempre nesta ordem: "Linha do tempo", "Exames". Cada aba tem 40 px de área de clique (44 na doca); a atual leva uma barra de 2 px na cor do texto, assentada na borda de baixo da aba; as outras acendem o fundo num tom (`--linha-escura`) ao passar o mouse e têm foco visível. Sem ícone, sem pílula, sem sombra (desde 29/11/2026; antes era texto sublinhado). Em todo topo fica à direita, logo antes da conta, na mesma linha e no mesmo lugar (desde 29/11/2026; antes, no topo grande, ficava depois da palavra da marca): trocar de seção não mexe nas abas. A escola não tem navegação (ela tem uma tela só). No telefone a navegação fica na doca escura do pé da tela, junto de "Enviar documento"; em tela de tarefa a doca é da ação da tarefa.
- **Conta** (`.conta`): em toda tela de seção (a casa da criança, Exames, a tela da escola), no alto à direita, na mesma altura em todas as telas (o meio em y = 31; no telefone, 26; nas telas de céu inteiro também): "Só dado fictício", o nome de quem usa, "Crianças" (só para quem acompanha mais de uma) e "Sair". No telefone cabe só "Só dado fictício" e "Conta", que abre uma folha com as mesmas duas saídas (quadro `conta-t` em `60-entrar.html`). Tela de tarefa não leva a conta: leva "Voltar". Desde 29/11/2026, os controles do topo são um conjunto só: "Crianças", "Sair" e "Conta" são botões de texto com a altura e o passar do mouse das abas, separados do nome de quem usa por um fio de 1 px; "Só dado fictício", sobre o escuro, é etiqueta chapada e menor, sem borda, para não parecer botão ao lado deles.
- **Voltar no telefone**: toda tela de tarefa tem `<a class="voltar-t">Voltar</a>` no alto à direita do topo curto, com "Só dado fictício" logo abaixo (como em `conferir-t` de `07-o-fio.html`).
- **"Enviar documento" no topo grande**: fica embaixo do nome da criança, fora da constelação. É o botão principal só quando não há nada esperando conferência; havendo, vira `.btn.sec` e o principal é o do registro ("Conferir 2 valores").
- Classes do topo: `topo escuro ceu-fundo` (e `ceu-anda` só no topo grande).

## O céu e as três estrelas

- O fundo (`.ceu-fundo`) é um céu de estrelas pequenas e apagadas. Nenhuma estrela do fundo pode ter o tamanho ou a luz das três da constelação: família, saúde e escola são as únicas grandes e claras, e a constelação abre uma clareira no céu em volta dela.
- `.cons.viva`: a constelação como desenho principal (entrada): as estrelas nascem uma a uma, a linha se desenha, e depois cada uma respira devagar.
- Estados da estrela da constelação: `.estrela` (presente: alguém desse grupo já cuida), `.estrela.acesa` (quem está usando), `.estrela.apagada` (ninguém desse grupo ainda: só o contorno). Não criar outros.
- `.ceu-anda` faz o céu andar em camadas e algumas estrelas cintilarem devagar. Só no topo grande e nas telas de céu inteiro (entrar). Topo curto não anda.
- Tela com fundo de céu diferente de `var(--escuro)` define `--fundo-ceu` com a cor do fundo.

## Peças

- Botão: `.btn` (principal), `.btn.sec` (contorno), `.btn.fraco` (neutro), `.desligado` com `disabled`, `.cheio` (largura toda), `.alto` (48 px, telefone). Um principal por tela.
- Campo: `.campo` com `<input>` e `.unidade`; `.em-uso` é o foco. Rótulo `.rotulo-campo` sempre visível, em cima.
- Selos (`.selo`): `conferido`, `aconferir`, `lendo`, `familia`, `manual`. O `aconferir` leva o ponto vazado do fio e o `conferido`, o ponto cheio (saem sozinhos, sem marcação). A estrela fica só no céu e na constelação. Laudo que a família enviou e conferiu leva "Conferido", com o texto "ainda sem conferência do médico" enquanto a médica não conferir.
- Folha (`.folha`, `.folha.nova`): o registro como papel branco. `.papel`: a página do laudo.
- Miniatura do laudo (padrão desde 28/11): a primeira página, 48 x 68 px, papel com linha de 1 px, pendurada no ponto de cada laudo que quem olha pode abrir (`.pendurada` entre o fio e a folha no computador, que por isso fica a 84 px do fio; `.registro.com-mini` com `.mini-t` dentro da folha no telefone); registro à mão e laudo que quem olha não pode abrir ficam só com o ponto, e o laudo novo não repete a página grande à direita.
- Visor (`.visor` com `.papel` e `.visor-barra`): o papel do laudo. No computador a página entra inteira na largura da janela do visor (660 px), do alto, com todas as colunas do laudo à vista, e "Página inteira" volta a esse jeito (pedido do Arthur em 29/11/2026; antes entrava com 992 px); no telefone, em tamanho de leitura, com 694 px numa janela de lado a lado (o papel passa por cima do fio), porque ali a página inteira fica ilegível. Abre do alto; a pessoa arrasta e chega perto. Os controles ("Mais longe", "Mais perto", "Página inteira" ou "Tela cheia", e a troca de página) ficam na barra embaixo, nunca em cima do papel. Num quadro em que o papel aparece já arrastado, a legenda diz que foi a pessoa que arrastou.
- Fecho (`.tela.fecho`): ao confirmar, o fio puxa a pipa: o ponto do fim fecha e a pipa do topo sobe 6 px e volta, uma vez.
- Fiando (`.fio-item.fiando`): "lendo" é o fio sendo fiado até o ponto da página em leitura, sem número. Dê ao item `--antes` de 48 px ou mais.
- Topo que encolhe: ao rolar a casa da criança, o topo grande vira o curto (pipa pequena, nome, navegação, conta, "Enviar documento"). Estado desenhado nos quadros `rolada-c` e `rolada-t`.
- Letra: `.r` (Sanduleak Redonda) só em título e número grande, com 20 px ou mais, peso único. Inter no resto.

## Regras de desenho (além das de `ideias/LEIA.md`)

- Canto só por `var(--raio)` (4 px: controle e folha) e `var(--raio-p)` (2 px: selo e papel). Nada de pílula. Círculo só no ponto do fio.
- Cor só pelos nomes de `base.css` e `fio.css`. O campo de trabalho é `var(--campo)` (Névoa, escolhida pelo Arthur); branco é só papel, folha e controle. Petróleo `#17877A` nunca em texto pequeno; botão e link em `var(--forte)`, e texto em `var(--forte)` só sobre branco (sobre o campo dá 4,3 para 1: ali o texto é `var(--tinta)` ou `var(--tinta-2)`).
- Linhas de 1 px. Sem sombra, sem degradê, sem vidro, sem emoji, sem ícone decorativo, sem rótulo pequeno em maiúsculas em cima de título, sem cartão dentro de cartão.
- Movimento: uma coisa de cada vez. O nome entra em foco, a estrela de quem usa nasce, o fio desce, o ponto pulsa três vezes e para. Em laço, só o céu (que anda devagar e cintila) e o fio sendo fiado enquanto o leitor lê. Com `?still=1` tudo aparece parado e completo.
- Texto contrastando pelo menos 4,5 para 1; alvo de toque de 44 px no telefone; nenhum texto abaixo de 13 px, e rótulo de campo com 14 px.
- Um botão principal por tela. Títulos sem pular nível (h1, h2, h3).
- Voltar de dentro de uma seção (como "Voltar para todos os exames", no gráfico) é botão neutro compacto, no alto, antes do título e alinhado com ele; nunca um texto sublinhado solto.
- Rolagem (revisão de 29/11/2026, em 1920 x 900, 1536 x 730, 1440 x 900, 1366 x 650, 390 x 844 e 360 x 640): a página só rola quando o conteúdo passa da janela e acaba logo depois do último conteúdo, com no máximo 48 px de respiro (no telefone, a doca mais 16 px). Uma barra de rolagem por tela: a coluna ao lado da linha do tempo acompanha a página, presa ao rolar, sem rolar por dentro. O laudo, a conferência e o registro aberto ocupam exatamente a altura da janela no computador, com o papel e a coluna rolando cada um por dentro, e a ação do fim ("Confirmar laudo", "Conferir também", "Registrar tipo e data") presa no pé da coluna, separada do que rola por um fio de 1 px. Nas telas de tarefa, o campo e o botão principal aparecem sem rolar; a entrada não rola nada em 1366 x 650 nem em 1280 x 620. No telefone nada fica atrás da doca, e a sobra de altura vai para o papel do laudo e para o campo de texto, nunca para vazio. Nenhuma rolagem de lado. O que tem altura fixa (o gráfico, o alto do céu, o campo de texto) encolhe com a altura da janela.
- Telas de céu inteiro: a palavra da marca tem a largura da pipa grande e fica em cima dela, no mesmo eixo (nas telas com pipa menor, como criar o histórico, a pipa fica centrada debaixo da palavra). Na janela baixa (de 900 a 620 px de altura), o alto encolhe com ela para a folha com os campos e o botão principal caber inteira sem rolar, e abaixo de 801 px cada passo de texto vira uma linha só; no telefone de 360 x 640, o primeiro campo e o botão principal ficam à vista. A palavra e a conta ficam na linha de cima, com o meio em y = 31, e a folha e a constelação ficam no quadro de 1440, sem buraco de céu entre elas.
- Palavras: "laudo", "valor", "exame", "gráfico" (nunca "fora da curva"), "conferir", "Confirmar página", "Guardar", "Mudar", "Não é exame", "Guardar sem gráfico", "Enviado por", "aviso", "observação", "Ciente", "Voltar".
- Toda tela leva "Só dado fictício" (`.ficticio`).
- Português do Brasil, frases curtas e factuais. Sem travessão (U+2012 a U+2015) em nenhum texto, nem em comentário. Sem "pronto", "100% seguro", "garantido". A palavra "estrelinha" não existe.
- Nunca interpretar valor de exame. Escola nunca vê exame. Nada marcado no papel do laudo. Só dado fictício, o mesmo de `ideias/LEIA.md`.

## O que não tocar

`ideias/base.css`, `fio.css`, `fio.js`, `07-o-fio.html` e as maquetes dos outros fluxos. Peça nova que pareça do sistema fica no `<style>` da própria maquete e é avisada na entrega.

## Para qual back se desenha

Desde 28/11 a tela é desenhada contando que os pedidos enviados ao Kristen foram atendidos, e a legenda do quadro diz o que o back de hoje ainda não faz. A lista do que passa a valer e as decisões de fluxo do Arthur estão em `revisao/rodada-2.md`.
