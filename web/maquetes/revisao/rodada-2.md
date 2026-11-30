# Rodada 2 (28/11/2026, de manhã): o que o Arthur decidiu depois da revisão

O Arthur leu `09-revisao.html` e respondeu. Este arquivo é a especificação da rodada. Vale junto com `LEIA.md` (o sistema, atualizado) e com `diretrizes.md` (a triagem da rodada 1: termos, acesso, um botão principal, um ponto aceso).

## O que ele disse

- Cor do campo: "gostei de névoa mesmo". Fechado.
- Ideias mais ousadas: "gostei delas". Entram: o fio puxa a pipa ao confirmar a página; o fio como eixo do tempo na lista de exames; "lendo" como o fio sendo fiado; o topo que encolhe ao rolar. A miniatura do laudo pendurada em cada ponto "depende de quando apareceria": vai num quadro separado, para comparar com e sem. "Qualquer coisa depois retiramos."
- A estrela do selo "Aguardando confirmação" fica como está.
- O céu: "nosso fundo padrão com essas várias estrelas passando estão na mesma cor das 3 estrelas principais de Família, Saúde e Escola, estão feio demais pq tudo se confunde ali com essas 3 estrelas, elas devem ganhar um destaque e isso deve ser observado se acontece em qualquer outro fluxo e pensar em como deixar mais bonito/animado/natural todas as estrelas atrás em harmonia com as 3 principais."
- Fluxo: "tudo que você colocou que pesa faz sentido então pode seguir nessa linha corrigindo tudo isso", e depois: "seria fazer no plano correto de que o back estaria correto". A entrada continua com e-mail e celular.
- A cena do vídeo segue pendente com o João. Os pedidos ao back já foram enviados ao Kristen.

## Regra nova: desenhar para o back corrigido

Até a rodada 1 a tela dizia a verdade sobre o back de hoje. Agora a tela é desenhada **contando que os pedidos ao back foram atendidos**, e a legenda de cada quadro afetado diz, numa frase, o que o back de hoje ainda não faz ("Hoje o back ...; a tela conta com o pedido enviado ao Kristen em 28/11."). Onde a rodada 1 deixou um quadro "de hoje" (por exemplo `lista-hoje-c`), ele fica, marcado na legenda como "Como é com o back de hoje".

O que passa a valer como dado, em todo arquivo:
- Existe "quem sou eu" e a lista de pessoas da criança: a tela sabe dizer "por você", o tipo de conta e o nome de quem enviou.
- O documento se explica: origem, quem pode conferir, valores a conferir, laboratório e data da coleta.
- A data de nascimento da criança vem do back.
- O laudo recusado aparece para quem enviou, com o motivo.
- Dá para descartar um laudo não confirmado.
- O valor corrigido é convertido da unidade impressa para a do catálogo, e a tela mostra o resultado.
- Os pontos de todos os exames vêm numa leitura só.
- O back confere quem pode baixar antes de pedir o código do dia.
- A médica que confere o laudo da família vê a página.
- Quem acompanha o pedido de vínculo é avisado quando o time decide.

Decisões de fluxo que mudam tela:
1. **Laudo sem nenhuma dúvida não pede conferência.** Lido sem dúvida, os valores entram em Exames e o laudo aparece como conferido, sem toque.
2. **Uma confirmação por laudo, não por página.** A pessoa decide o que ficou em dúvida em todas as páginas e confirma uma vez ("Confirmar laudo"). Página sem dúvida não pede nada.
3. **O laudo da família entra sinalizado e o médico confere depois.** Registro da família: "Enviado pela família, ainda sem conferência do médico", mesmo depois de a família conferir. A médica abre, vê o papel e os valores, e "Conferir também" fecha a conferência dela. Depois disso: "Conferido pela família e por Dra. Iolanda Ferraz Quintal".
4. **A linha do tempo segue a data do documento** (coleta, ou a data informada no registro à mão). O dia em que entrou vai na linha de meta ("enviado em ...").
5. **Unidade diferente:** a pessoa digita o número como está no papel, na unidade do papel, e a tela mostra em texto o que vai ser guardado ("Será guardado como 353.000 /mm³"). É conta de unidade, não interpretação.
6. **Entrada:** e-mail e celular, como está. A foto do laudo continua fora.

Não muda: selos na linha do tempo, escala do gráfico, tema livre na escola, nível essencial e escola sem ver nomes na constelação.

## O céu e as três estrelas (vale para todo arquivo)

O sistema mudou (`ceu.css`, que entra por `fio.css`): `.ceu-fundo` agora é um céu de estrelas pequenas e apagadas, em três profundidades; com `.ceu-anda` as camadas andam em velocidades diferentes e algumas cintilam devagar. As três estrelas da constelação são as únicas grandes e claras, e a constelação abre uma clareira no céu em volta dela. Estados da estrela, iguais em todo arquivo:

- `.estrela`: presente, alguém desse grupo já cuida (cheia, luz de apoio).
- `.estrela.acesa`: quem está usando (cheia, branca).
- `.estrela.apagada`: ninguém desse grupo ainda (só o contorno).

O que cada agente faz no seu arquivo:
- Tirar todo estilo local que mude a cor, o tamanho ou o fundo das estrelas da constelação ou do céu (inclusive "meio acesa" e cores escuras para estrela apagada) e usar os três estados do sistema.
- Olhar cada captura procurando qualquer estrela, ponto ou enfeite do fundo que dispute com as três estrelas, com a pipa, com o fio ou com texto. Nenhuma estrela do céu pode ficar com o tamanho ou a luz de uma das três.
- Se a tela tem fundo de céu que não é `var(--escuro)`, definir `--fundo-ceu` com a cor do fundo, para a clareira e o miolo da estrela apagada casarem.
- `.ceu-anda` só no topo grande e nas telas de céu inteiro (entrar). Topo curto de tarefa não anda.

## Peças novas do sistema

- **Fecho** (`.tela.fecho`): ao confirmar, o fio puxa a pipa. O trecho final do fio chega, o ponto do fim fecha, a pipa do topo sobe 6 px e volta, uma vez. Na maquete toca ao abrir o quadro de confirmado.
- **Fiando** (`.fio-item.fiando`): "lendo" é o fio sendo fiado. O trecho que chega ao ponto da página em leitura se desenha, para e recomeça, sem número. Dê ao item `--antes` de 48 px ou mais. Depois de uns 30 s fica inteiro e a tela diz "Ainda lendo".
- **Topo que encolhe**: ao rolar a casa da criança, o topo grande vira o topo curto (pipa pequena no fio, nome, navegação, conta e "Enviar documento"). Desenhar o estado rolado em quadros próprios (`rolada-c`, `rolada-t`).

## Como entregar

Edite só o seu arquivo. Capture, abra cada PNG e corrija o que vir. Rode `python -I web/maquetes/conferir-texto.py web/maquetes/<arquivo>.html`. No máximo 5 quadros novos. Resposta final, até 300 palavras: o que mudou; quadros novos; o que não deu para fazer e por quê; dúvidas para o Arthur.
