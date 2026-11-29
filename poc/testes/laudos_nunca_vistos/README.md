# Laudos que as regras nunca viram

## Para que serve

As conferências por código (`poc/testes/conferir_leitura.py`) foram escritas em 19/11/2026 olhando os erros de leitura de 12 laudos, de dois laboratórios fictícios (Quelvara e Lumeral). Acertar nesses laudos prova pouco. Este teste mede as mesmas regras, sem mudar uma linha, em laudos que elas nunca viram: dois laboratórios novos, com modelos de laudo novos, e quatro crianças novas.

Desenho escolhido pelo João em 21/11/2026, entre três opções: laboratórios e crianças novos, com os mesmos 36 exames do catálogo.

## Como foi feito, na ordem

1. **Congelamento.** Antes de existir qualquer laudo novo, a impressão digital das regras, do programa que junta nomes e do catálogo foi gravada em `congelamento.json` (21/11/2026, 17h36 UTC). Regras e catálogo não mudam até o resultado estar medido e registrado.
2. **Material para quem cria.** A pasta `para_o_agente/` tem a lista dos 36 exames sem os sinônimos do catálogo (`exames.json`) e os dois laboratórios antigos só como exemplo de formato, com os nomes de exame e os títulos de seção apagados.
3. **Criação às cegas.** Dois agentes de IA isolados, um por laboratório, sem acesso a esta conversa. Cada um recebeu a lista do que podia abrir (o material acima, o código do gerador e os dois modelos visuais antigos) e do que não podia: as regras, o catálogo, os laboratórios antigos, os lotes, as rodadas, as medições e o cofre. O pedido não dizia como a leitura falha nem como é conferida. Um recebeu o perfil "porte médio, capital, sistema de laudo moderno" e o outro "pequeno, interior, sistema de laudo antigo", para os dois saírem diferentes.
4. **Resultado da criação.** `laboratorios/ibirune.json` com o modelo `campos_rotulados`, e `laboratorios/orvalim.json` com o modelo `listagem_pontilhada`, em `poc/laudos-sinteticos/`. Os dois trazem `"nomes_livres": true`: o nome impresso de cada exame foi escolha do agente. Dos 72 nomes escolhidos (36 por laboratório), 22 não estão entre os sinônimos do catálogo: 12 do Ibirune e 10 do Orvalim.
5. **Lote.** Semente 20261121, perfis a, b, c e d (os perfis b, epilepsia, e d, bagunçado, nunca tinham rodado), 6 coletas por criança: 24 laudos, 49 páginas, 370 exames, 12 laudos de cada laboratório. O `conferir.py` do gerador passou, com 9.886 verificações.
6. **Lotes registrados:** L-20261121-01 (PDF limpo), L-20261121-02 (foto ruim, com semente nova para a foto) e L-20261121-03 (a mesma foto ruim, endireitada por código).

## O que cada agente declarou ter aberto

Os dois declararam a mesma lista: `para_o_agente/exames.json`, os dois exemplos de formato, `gerar_fichas.py`, `gerar_laudos.py`, os cinco arquivos de `nucleo/`, os dois modelos visuais antigos, os próprios arquivos e as prévias que geraram. Os dois declararam que não abriram nenhum arquivo proibido.

Um desvio pequeno: o agente do Ibirune viu, ao listar a pasta `modelos/`, o nome da pasta do outro (`listagem_pontilhada`) e por isso desistiu de usar linhas pontilhadas. Os dois laudos não são totalmente independentes entre si. Isso não toca as regras.

## Ajustes nos programas de medida, feitos depois do congelamento

Nenhum mexe nas regras nem no catálogo. As impressões digitais de antes estão em `congelamento.json`.

- `laudos-sinteticos/conferir.py`: laboratório com `"nomes_livres": true` não é reprovado por imprimir nome que o catálogo não tem como sinônimo. O conferidor conta esses nomes.
- `testes/registrar_lote.py`: o registro do lote passa a dizer em que pasta o lote mora.
- `testes/medir_defesas.py`: acha a ficha de resposta pela pasta do registro e recusa a medida se a ficha não for a do lote. Sem isso, a ficha do lote novo seria confundida com a do antigo, porque os arquivos têm o mesmo nome.
- `preparo/endireitar_lote.py`: aceita a pasta do lote novo.

Conferido depois dos ajustes: as 24 rodadas de 19/11 dão exatamente as mesmas medidas de conferência que estavam gravadas.

## Resultado, em 21/11/2026

Nove rodadas, uma por cenário (R-20261121-10 a 18): três séries de modelo e servidor, em PDF limpo, foto ruim e foto ruim endireitada. Em 3.330 exames lidos, 30 saíram com o valor errado, e os 30 foram para confirmação. Nenhum seguiu sem aviso. O custo foi de 919 itens em 3.344 mandados para confirmação (27%), e de 34% até no PDF limpo, onde os laboratórios antigos davam zero. A leitura completa, com as causas, está no cofre, na nota "Rodadas de teste". As repetições 2 e 3 são as rodadas R-20261121-110 a 118 e 210 a 218.

As regras continuam congeladas. Uma versão nova, desenhada a partir destes achados, só vale se for medida num terceiro lote, também criado às cegas.

## Terceiro lote e versão 2 das regras, na noite de 21/11/2026

A versão 2 das regras foi escrita olhando os erros do lote acima, então nele ela não é teste às cegas. Para medi-la de verdade, a versão 2 foi congelada (`congelamento-v2.json`) e dois agentes novos criaram mais dois laboratórios, sem ver as regras, o catálogo nem os laboratórios anteriores: `dalvorim` (modelo `impressao_hospitalar`) e `ganduva` (modelo `duas_colunas`). Os dois declararam a mesma lista de arquivos abertos dos agentes anteriores e nenhum arquivo proibido.

Lote: semente 20261122, quatro crianças novas, 24 laudos, 24 páginas e 356 exames. Lotes registrados: L-20261121-04 (PDF limpo), L-20261121-05 (foto ruim) e L-20261121-06 (foto ruim endireitada). Rodadas R-20261121-310 a 332, só no vLLM com o modelo de 4B, três por condição.

Resultado: nenhum valor errado passou sem aviso. Foram para confirmação 7,0% dos itens no PDF limpo, de 7,2% a 11,7% na foto ruim endireitada e cerca de 60% na foto ruim sem endireitar. Neste lote a versão 1 daria o mesmo resultado. O que a versão 2 fez em cada rodada fica em `rodada.defesas.v2.json`, ao lado do registro da versão 1.

Programas novos em `poc/testes/`: `medir_versao_2.py`, `simular_aprendizado_de_nomes.py`, `simular_segunda_leitura.py`, `conferir_datas.py` e os testes `teste_conferir_leitura_v2.py` e `teste_conferir_datas.py`.

## Limites honestos

- **O catálogo é o mesmo.** Os 36 exames, as unidades e as faixas plausíveis que as regras usam vêm do mesmo catálogo fictício que gera os laudos. O teste é às cegas para o modelo de laudo, os nomes impressos, os títulos de seção e as crianças. Não é às cegas para exame, unidade ou faixa que o catálogo não conhece.
- **Quem criou os laboratórios foi um modelo de IA,** a partir do que conhece de laudos brasileiros. Os laudos não saíram de laudos reais e não foram revistos por alguém de laboratório.
- **Não dá para provar o que o agente abriu.** A lista acima é a que cada agente declarou.
- **Quem orquestrou conhecia as regras e os erros de 19/11.** O pedido aos agentes foi escrito sem citar nenhum dos dois, mas a escolha dos perfis dos laboratórios foi de quem conhecia.
- **A foto continua simulada por código,** com a folha lisa sobre uma mesa de cor uniforme.
- **O banco de nomes das crianças é o mesmo do gerador,** então as crianças novas têm nomes sorteados da mesma lista curta (nenhum igual aos do lote antigo).
