# Diretrizes da leva de correção (28/11/2026)

Sete revisores olharam as seis maquetes. Os relatórios estão nesta pasta:

- `v1-envio-e-conferencia.md`, `v2-linha-do-tempo-e-exames.md`, `v3-escola-entrada-e-acesso.md`: telas contra o back.
- `v4-fluxos-de-ponta-a-ponta.md`: travessias, termos, cena do vídeo.
- `d1-acabamento-e-marca.md`, `d2-usabilidade-computador.md`, `d3-usabilidade-telefone-e-acesso.md` (medidas em `d3/`).

Este arquivo diz o que entra agora, o que não entra e como decidir. Quem corrige uma maquete lê os sete relatórios procurando as linhas do seu arquivo, e este arquivo inteiro.

## Qual back vale

O back de hoje é `origin/kristina` em `608967d`, o mesmo de `web/contrato`. O commit `38faaf8` é a ponta de `origin/arthur-correcoes-back`: correções que ainda não entraram na branch do Kristen. Os revisores compararam com `38faaf8`. Regra: a tela diz a verdade sobre o back de hoje (`608967d`). Onde o back corrigido muda a tela, escreva na legenda do quadro "Com as correções do back: ...". Na dúvida entre os dois, confira com `git show origin/kristina:backend/<caminho>`.

Antes de aplicar um achado de back, confira a prova citada (arquivo e linha). Se não bater, não aplique e diga na entrega.

## Entra agora (defeito)

1. **Texto falso sobre o comportamento.** Toda frase que o back desmente é reescrita para o que acontece de verdade, ou sai.
2. **Dado que o back não manda.** Sai da tela, ou fica com a legenda dizendo "Provisório: depende de ..." quando é lacuna já pedida (rota de pessoas, quem sou eu, origem, número de coletas, nascimento). Nome de pessoa na constelação só para a médica nível tudo e para a responsável, e marcado como provisório; para nível essencial e escola a constelação mostra só Família, Saúde e Escola, com "Você" na estrela acesa.
3. **Caminho quebrado.** Todo cartão que abre algo é um link de verdade (o título é o link). Toda tela tem como voltar. Toda tela com criança tem a conta (ver LEIA.md, "Conta").
4. **Sistema.** Aplicar o que mudou em `LEIA.md` e `fio.css`: visor do papel (controles embaixo, página em tamanho de leitura), ponto vazado para o que ainda não aconteceu (um só ponto aceso por tela), "Voltar" no telefone, conta, navegação no mesmo lugar em todo arquivo, movimento mais calmo (já está em `fio.css`; não crie pulso nem brilho novo).
5. **Um botão principal por tela.** O resto vira `.btn.sec` ou `.btn.fraco`.
6. **Acesso.** Ordem de títulos sem pular nível; todo alvo de toque do telefone com 44 px ou mais; nenhum texto abaixo de 13 px, rótulo de campo com 14 px; contraste de 4,5 para 1 ou mais (Petróleo forte só sobre branco); nada escondido atrás da doca; botão com nome que se explica sozinho para leitor de tela (`aria-label` quando o texto é só "Ver", "Abrir", "Trocar"); campo de data: diga na ajuda "Só os números: o campo põe as barras" (o código do aplicativo vai pôr).
7. **Termos**, iguais nos seis arquivos (tabela abaixo).
8. **Quadros que faltam** para o fluxo fechar, quando o relatório aponta como "bloqueia": no máximo 5 quadros novos por arquivo, os mais graves primeiro.

## Não entra agora (é decisão do Arthur, do João ou do Kristen)

- Ideias do grupo C de `d1` e qualquer mudança de direção visual.
- Tirar selos da linha do tempo ("selo só para exceção"), trocar a cor do campo, tirar ou mudar a estrela do selo.
- Qualquer coisa que peça mudança no back. A tela fica honesta com o back de hoje e a legenda diz o que falta.
- Cortes de passo que dependem do back (mandar a decisão junto com a confirmação, por exemplo).

Liste na entrega tudo o que caiu aqui, em duas listas: "decisão do Arthur" e "pedido ao back".

## Termos (valem nos seis arquivos)

| Use | Não use | Nota |
|---|---|---|
| laudo | exame (para o documento) | "laudo" é o documento de exames; "documento" é o genérico ("Enviar documento") |
| valor | resultado, item | cada número lido do laudo |
| exame | | o tipo (hemoglobina glicada); a seção é "Exames" |
| gráfico | curva | "o gráfico de cada exame". Nunca "fora da curva": lê-se como "fora do normal" |
| conferir | validar, checar | olhar o valor contra o papel |
| Confirmar página | finalizar, concluir | fecha a página depois de todas as decisões |
| Guardar | Salvar, Corrigir (como botão) | grava o valor digitado |
| Mudar | Editar, Desfazer | troca uma decisão antes de confirmar a página |
| Não é exame | | o leitor tomou por exame algo que não é |
| Guardar sem gráfico | Deixar de fora da curva | nome de exame não reconhecido: "O valor fica guardado no laudo e não entra nos gráficos de exame." |
| Aguardando confirmação | Aguardando o autor, Aguardando a família conferir (como selo) | selo, sempre com a estrela |
| Conferido | Confirmado (como selo) | selo do laudo com todas as páginas confirmadas |
| Enviado por | Conferido por | o back guarda quem enviou; nenhuma rota diz quem conferiu |
| aviso | alerta | o que quem cuida manda para a escola |
| observação | nota, registro | o que a escola escreve |
| Ciente | Lido, OK | |
| Voltar | Cancelar (para sair de uma tela) | "Cancelar" só fecha um diálogo |
| Crianças, Sair | Trocar criança, Logout | |

Contagem do laudo da cena, igual em todo lugar: 17 valores lidos, 15 sem dúvida, 2 para conferir. Depois de confirmar: 16 valores conferidos e 1 guardado sem gráfico. Não dizer "entraram nas curvas": valor com uma coleta só não tem gráfico; dizer "estão em Exames".

Título do registro: o back não manda título. Laudo lido: "Laudo de exames, <laboratório>". Sem leitura automática: o tipo que a pessoa informou. Nunca "Hemograma, Lumeral": é "Laudo de exames, Lumeral Medicina Diagnóstica".

Data no fio da linha do tempo: é o dia em que o registro entrou (a ordem do back é a de entrada). A data da coleta fica na linha de meta.

## Decisões já tomadas pelo Arthur que as telas têm de respeitar

- Enviar e conferir são uma tela só; quem envia confere.
- O que a família envia entra sinalizado ("enviado pela família, ainda sem conferência do médico"), para o médico saber e conferir também.
- Na conferência aparece só o que ficou em dúvida; o resto fica recolhido.
- O médico "tem pouco saco": cortar passo antes de acrescentar.
- A cena do vídeo é gravada no computador e no telefone.
- O fio da pipa, como está na linha do tempo e na conferência, não muda.

## Como entregar

Edite só o seu arquivo. Capture com `python -I web/maquetes/capturar.py web/maquetes/<arquivo>.html <pasta de capturas> --parado`, abra cada PNG e corrija o que vir. Rode `python -I web/maquetes/conferir-texto.py web/maquetes/<arquivo>.html`. Resposta final, até 350 palavras: o que aplicou (por relatório), o que não aplicou e por quê, quadros novos, a lista "decisão do Arthur" e a lista "pedido ao back".
