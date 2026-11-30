# Cinco ideias de layout das telas

Maquetes estáticas, em HTML, para o Arthur escolher a estrutura do aplicativo antes de qualquer tela ser codada. Feitas em 27/11/2026, depois de ele não gostar dos três arranjos de `../05-arranjos-do-conferir.html`: os três eram a mesma tela branca, com linhas finas e a marca reduzida a um logotipo no canto.

Cada ideia é uma estrutura diferente. Todas usam a mesma marca, os mesmos efeitos do site e os mesmos dados fictícios, para que a comparação seja só de estrutura.

## Arquivos

| Arquivo | O que é |
|---|---|
| `base.css` | Fontes, cores, marca (como máscara na cor do texto), céu de estrelas, quadros e peças neutras. Gerada a partir de `identidade/marca`; não editar à mão. |
| `capturar.py` | Captura as quatro telas de uma ideia com o Chrome sem janela. |
| `ideia-1-o-fio.html` a `ideia-5-a-sanfona.html` | Uma ideia por arquivo, quatro telas em cada. |
| `../06-cinco-ideias.html` | A página de escolha, com as cinco lado a lado. |

Cada arquivo de ideia, aberto direto, mostra as quatro telas em tamanho real, uma embaixo da outra. Com `?tela=inicio-c`, `conferir-c`, `inicio-t` ou `conferir-t`, mostra só aquela tela, no tamanho exato. Com `&still=1`, tudo parado.

## As quatro telas de cada ideia

| Código | Tela | Tamanho | Quem está usando |
|---|---|---|---|
| `inicio-c` | Linha do tempo da criança (é a primeira tela do aplicativo, Fluxo 4) | computador, 1440 x 900 | Dra. Iolanda Ferraz Quintal |
| `conferir-c` | Enviar e conferir o laudo, no momento da cena do vídeo (Fluxo 1) | computador, 1440 x 900 | Dra. Iolanda Ferraz Quintal |
| `inicio-t` | Linha do tempo da criança | telefone, 390 x 844 | a família (a mãe, responsável) |
| `conferir-t` | Enviar e conferir o laudo, no momento da cena | telefone, 390 x 844 | a família |

## Dados fictícios (os mesmos nas cinco)

Tudo inventado. Nenhum dado real.

**Criança:** Benício Pedrassi Ervedal, 9 anos (nasceu em 31/08/2017).

**Quem cuida** (a constelação da marca: família, saúde, escola):
- Família: a mãe, responsável (o back não tem nome para o responsável; aparece como "Família" ou "Você").
- Saúde: Dra. Iolanda Ferraz Quintal, CRM conferido, nível tudo. Taíssa Moreira Valente, nível essencial (sem selo: "não verificado").
- Escola: Escola Girassol de Exemplo, nível essencial.

**Sobre a criança** (cartão escrito pela família, com o selo "informado pela família"; não é resumo clínico):
- Comunicação: frases curtas, com apoio visual.
- O que acalma: fone abafador e um canto calmo.
- Numa crise: levar para um lugar calmo e falar baixo. Não segurar pelo braço.
- Restrição alimentar: nenhuma informada.

**Linha do tempo** (do mais novo ao mais antigo). O back de hoje só tem laudo de exame, documento sem leitura automática e registro à mão. Relatório de profissional, consulta e terapia ainda não entram.
1. Hoje, 27/11/2026. **Laudo de exames, Laboratório Quelvara**, coleta em 19/03/2024. Acabou de ser enviado e lido. Situação: **aguardando confirmação, 2 valores para conferir**. Quem enviou: quem está na tela.
2. 26/11/2026. **Hemograma, Lumeral Medicina Diagnóstica**, coleta em 12/08/2024. Conferido por Dra. Iolanda Ferraz Quintal (verificado).
3. 05/09/2025. **Relatório de fonoaudiologia**, registrado à mão (sem leitura automática: data e tipo informados por Taíssa Moreira Valente, não verificado).
4. 18/10/2023. **Laudo de exames, Laboratório Quelvara**, coleta em 17/10/2023. Enviado e conferido pela família.
5. 12/04/2023. **Laudo de exames, Laboratório Quelvara**, coleta em 11/04/2023. Enviado e conferido pela família.

**Exames com mais de um ponto** (só valores já conferidos; o laudo novo ainda não entrou):

| Exame | 11/04/2023 | 17/10/2023 | 12/08/2024 |
|---|---|---|---|
| Hemoglobina glicada (HbA1c), % | 5,2 | 5,0 | 5,4 |
| Glicose, mg/dL | 84 | 80 | 89 |
| Colesterol total, mg/dL | 151 | 160 | 146 |
| Hemoglobina, g/dL | 12,9 | 13,0 | 13,2 |

Referência impressa da hemoglobina glicada: "4,0 a 5,6 %" (Quelvara) e "4,0 - 5,6" (Lumeral). A referência aparece só como texto copiado do laudo, nunca como faixa desenhada.

**O laudo da cena** (`../../duplo/acervo/laudo01-p1.png`, 1240 x 1708 px, Laboratório Quelvara de Análises Clínicas, coleta 19/03/2024, página 1 de 1, 17 valores lidos):
- 15 valores lidos sem dúvida. Ficam recolhidos numa linha: "15 valores lidos sem dúvida", com "Ver". Entre eles: Glicose 82 mg/dL, Colesterol total 156 mg/dL, TSH 1,94 uUI/mL, Prolactina 5,4 ng/mL.
- **Item 1, Hemoglobina glicada (HbA1c).** No papel está 5,1 %. O leitor leu "51 %". Motivo `fora_da_faixa_plausivel`, texto na tela: "O leitor não tem certeza deste número. Confira no laudo." Referência impressa: "4,0 a 5,6 %". Ação principal: campo "Valor que está no laudo" com a unidade "%" ao lado e o botão "Guardar". Saída: "Não é exame". O botão "Certo" não existe aqui: o back só aceita "Certo" quando o leitor converteu o valor, e nenhum item barrado chega convertido. No momento da cena, a pessoa já digitou "5,1" no campo.
- **Item 2, GAMA GT.** O leitor não reconheceu o nome deste exame e leu "12 UI/L". Texto: "O leitor não reconheceu o nome deste exame. Este valor fica guardado no laudo e não entra no gráfico." Única ação: "Guardar sem gráfico". Não prometer que entra depois.
- **Confirmar a página:** desligado enquanto faltar decisão, dizendo quantas faltam ("Faltam 2 decisões").
- **Página inteira em dúvida:** há laudos com 14 a 25 itens para conferir. A estrutura tem de aguentar isso sem virar castigo (dizer na ideia como fica).

## Regras que valem para as cinco (decididas; não mudar)

**Do Arthur:**
- Enviar e conferir são uma tela só. Quem envia confere. A foto ou o PDF aparece antes de enviar.
- Na conferência aparece só o que o leitor deixou em dúvida. Os valores aceitos ficam recolhidos.
- O que a família envia aparece com o selo "Enviado pela família".
- O médico usa no computador e "tem pouco saco": cortar passos antes de acrescentar. A família usa o telefone.
- A cena do vídeo (laudo lido e valor errado barrado, uns 9 segundos) será gravada no computador e no telefone: a tela de conferir tem de ficar boa e legível nos dois.
- O front de 21/11 foi recusado por faltar a cara da marca e por o fluxo sair diferente do imaginado. A marca entra inteira desde a primeira tela.
- A Linha do tempo é a primeira tela do aplicativo. "Enviar documento" sai da linha do tempo.

**Da marca e do site (os "efeitos"):**
- O fio da pipa é a espinha: sai da pipa, liga as coisas, desenha-se conforme a pessoa avança e para antes de tocar em cada ponto, como na constelação.
- Campos inteiros de cor (Petróleo escuro, Petróleo forte, Petróleo claro) no lugar de seções brancas. Branco só no que é papel ou tela de trabalho.
- O céu: o padrão de estrelas da marca, nos campos escuros.
- A marca explica o produto: as três estrelas da constelação são a família, a saúde e a escola; a pipa é a criança. A estrela de quem está usando acende.
- A estrela fica só no céu: marcador de lista é o ponto do fio, nunca estrela. A estrela nunca representa a criança.
- O título chega desfocado e entra em foco. O ponto no fim do fio fica aceso.
- Quem pede menos movimento (`?still=1` ou a preferência do sistema) vê tudo parado e completo.
- Paleta Petróleo; Redonda em título e número grande (20 px ou mais, peso único, sem negrito falso); Inter no texto. Linhas de 1 px. Sem sombra, sem degradê, sem emoji, sem ícone decorativo, sem vidro. Nada com cara de IA. Marca sempre de uma cor só.
- O Petróleo `#17877A` nunca leva texto pequeno (4,4 sobre branco). Botão e link em `#147A6E`.

**Do produto e do back:**
- Nunca interpretar valor de exame: nada de "alto", "baixo", "alterado", "normal", cor por valor, faixa desenhada, seta ou aviso sobre a saúde. O aviso fala da leitura ("o leitor não tem certeza"), nunca da criança.
- Só valor conferido aparece em curva. Valor em dúvida nunca aparece na curva, nem apagado.
- Escola nunca vê exame.
- O back não sabe em que linha do papel está cada valor (o leitor não devolve a posição). Nada de marcar, realçar ou recortar a linha do item no papel do laudo, nem apontar para ela (D18 descartou destacar o trecho). No telefone, a faixa do laudo é um recorte fixo do alto da página.
- Toda tela leva o aviso "Só dado fictício".
- Sem "pronto", "100% seguro", "garantido". A palavra "estrelinha" não existe.
- Português do Brasil, sem travessão (U+2012 a U+2015) em nenhum texto, nem em comentário de código.
