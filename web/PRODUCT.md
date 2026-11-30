# Product

<!-- impeccable:product-schema 1 -->

Registro curto do produto para o trabalho de interface. A fonte da verdade é o cofre do time (branch `cofre`) e o `AGENTS.md` da raiz. Se algo aqui divergir deles, vale o cofre.

## Platform

web

## Stack

React, TypeScript e Vite, escolhidos pelo Arthur em 21/11/2026. CSS Modules com variáveis. As telas falam só com `src/api/cliente.ts`, que chama o back do time (pasta `backend/` das branches `kristina` e `dev`) pelo proxy do Vite. Em desenvolvimento, o mesmo proxy pode apontar para o servidor falso de `duplo/`. O formato de cada resposta vem de `contrato/`.

## Users

- **Médico (psiquiatra da infância):** usa no PC, do consultório ou pessoal, entre uma consulta e outra. Tem pouca paciência para tela: cada passo a mais custa a adesão dele.
- **Responsável pela criança:** envia laudos pelo celular ou pelo computador, em PDF. Foto fica para depois.
- **Escola:** vê o cartão "Sobre a criança" e registra uma observação curta. Nunca vê exame.

## Product Purpose

Histórico de saúde da criança guardado pela família. Quem cuida envia o documento que já tem, o sistema lê e organiza, e cada exame vira uma curva ao longo do tempo. O fim é a criança mais bem tratada; o histórico é o meio.

## Positioning

O profissional não preenche nada a mais: envia o que já produz. O médico vê todas as curvas de uma vez, em vez de abrir laudo por laudo. A família decide quem vê.

## Operating Context

- Prova de conceito para o Sebrae Supernova e o AI4Good, com crianças fictícias com TEA, psiquiatria e escola.
- Documentos de entrada: laudo de exame laboratorial em PDF. Foto e relatórios de profissionais entram depois.
- Enviar e conferir são uma tela só. Quem envia confere. O que a família envia entra sinalizado até o médico conferir.

## Capabilities and Constraints

- **Mostrar e nunca indicar (D78):** nenhum aviso de valor alto ou baixo, nenhuma cor de alterado, nenhuma faixa pintada no gráfico, nenhuma sugestão de repetir exame. Referência só como texto copiado do laudo.
- **Conferência mede a leitura, não a saúde (D90):** valor que não passa nas conferências por código pede confirmação de uma pessoa, e o motivo fala da leitura.
- **Nada é editado nem apagado** depois de entrar. Correção vira registro novo.
- **Só dado fictício**, com aviso fixo na tela. A leitura vem do simulador do leitor de laudos, que devolve leituras gravadas de laudos fictícios.
- **Conferência no back de hoje (visto em 26/11/2026):** item em dúvida com exame reconhecido aceita "Corrigir" ou "Não é exame"; item com nome não reconhecido só aceita "Não é exame"; "Certo" só vale quando o leitor entrega o valor convertido. Desde a rodada 2 (`maquetes/revisao/rodada-2.md`) há uma confirmação por laudo, "Confirmar laudo", que só liga com todos os itens em dúvida decididos; o back de hoje confirma página a página, e o front faz isso no mesmo clique.
- **Em aberto:** nome do produto (a interface usa uma constante), faixa de referência na curva (a validar com um psiquiatra), quais relatórios entram depois.

## Brand Commitments

- Marca fechada em 21/11/2026, em `identidade/` (manual na versão 0.2): Petróleo escuro `#0E2F33` (marca e texto), Petróleo `#17877A` (destaque; não recebe texto pequeno), Petróleo forte `#147A6E` (texto, link e botão sobre fundo claro), Petróleo claro `#E3F2EF` (fundo suave) e branco. Letra Sanduleak Redonda em título e número grande (20 px ou mais, peso único); Inter no texto. Linhas de 1 px. Sem gradiente, sombra, emoji ou ícone decorativo. "Nada com cara de IA." A paleta não tem cor de erro: decide-se nas maquetes.
- A seção 12 do `AGENTS.md` ainda descreve o azul antigo; para a interface vale a marca de `identidade/`.
- A interação é sóbria e igual em todo lugar: a coisa responde no próprio lugar, no tom da peça, em 150 ms, e nada novo aparece que não seja texto (`src/ui/LEIA.md`, "A linguagem de interação").
- Português do Brasil, frases curtas e factuais, sem travessão.
- Nunca dizer "pronto", "100% seguro" ou "em conformidade". Dizer "conferência", nunca "antifraude".

## Evidence on Hand

- Mapa de navegação do Arthur (`mapa-de-navegacao-v5.excalidraw`, em `sessao/referencias/` da branch `arthur`; não vai para a `dev`): os 4 fluxos do MVP são envio de exame com conferência, exames em curva, tela da escola e linha do tempo.
- Maquetes em `maquetes/`. Nenhuma tela recebe código antes de a maquete dela ser aprovada pelo Arthur.
- Quatro telas antigas em `prototipo/telas-referencia/` (nome provisório PulseCare). Não são referência de identidade nem de conteúdo.
- Nenhum dado real, nenhum depoimento e nenhum número de uso. Nada disso pode ser inventado na interface.

## Product Principles

1. O documento é a prova: todo valor aparece ao lado de onde foi lido.
2. Menos um toque para o médico vale mais que uma função nova.
3. O sistema mostra; quem interpreta é o profissional.
4. Toda informação diz de onde veio e quem conferiu.

## Accessibility & Inclusion

Famílias e profissionais com pouco tempo e letramento digital variado. Texto com contraste de pelo menos 4,5:1, alvos de toque de 44 px no celular, todo gráfico com tabela equivalente, nada que dependa só de cor.
