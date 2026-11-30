# Sanduleak

Histórico de saúde da criança que precisa de vários cuidados ao mesmo tempo. O laudo de exame enviado pela
família ou pela profissional é lido por IA, conferido por código e por uma pessoa, e vira curva. O sistema
mostra e nunca indica: não diz se um valor é bom ou ruim nem recomenda nada.

Projeto inscrito no Hack Brasil 2026, trilha Saúde & bem-estar. Todo dado deste repositório é fictício.

## Experimente

A demonstração no ar fica em `https://demo.sanduleak.org/demo/`. Ela dá um acesso só seu, com três contas
(a mãe, a profissional e a escola) e uma criança fictícia que já tem dois laudos no histórico. Os códigos de
entrada, que no produto chegariam por e-mail ou SMS, aparecem na própria página da demonstração. Baixe um dos
laudos de exemplo, envie, veja a leitura, confira os itens em dúvida e veja a curva. Como escola, veja o
cartão da criança e o aviso da profissional: a escola nunca vê exames.

### Na sua máquina

Precisa de Docker com Compose e de Python 3.10 ou mais novo.

```
python demo/gerar_env.py --local
docker compose -f demo/compose.yaml --env-file demo/.env up -d --build
```

Depois, abra `http://localhost:8080/demo/`. Na primeira subida, o painel leva alguns minutos para preparar os
acessos.

## O que é real e o que é simulado

| Parte | Na demonstração |
|---|---|
| Telas, back, banco, armazenamento, permissões e registro de acessos | Reais |
| Leitura do laudo pela IA | Gravada: o simulador devolve, pelo mesmo contrato do serviço real, as leituras que o motor de verdade fez antes nesses mesmos laudos fictícios |
| Conferência por código dos valores lidos | Real, aplicada sobre a leitura gravada |
| E-mail e SMS | Simulados: as mensagens caem numa pasta, e a página da demonstração mostra os códigos |

O motor de verdade está todo neste repositório, com os testes: a caixa isolada que abre cada PDF numa máquina
virtual nova e sem rede (`ia/caixa/`), a leitura com o modelo aberto e as conferências (`ia/leitura/`) e o
módulo de ingestão que comanda as duas (`ia/modulo/`). Ele não fica ligado na demonstração porque precisa de
placa de vídeo. A demonstração e o simulador só aceitam os laudos fictícios da lista do projeto, de propósito:
o sistema recusa qualquer outro arquivo para que nenhum dado real de saúde entre aqui.

## Como está organizado

| Pasta | O que tem |
|---|---|
| `ia/` | Motor de leitura: caixa isolada, leitura, módulo de ingestão, contrato e simulador |
| `poc/` | Laudos fictícios, gerador, medidores e os registros das rodadas de teste da leitura |
| `infra/` | Código de nuvem da prova de conceito (OpenTofu e roteiros) |
| `backend/` | API em .NET 10 com PostgreSQL e armazenamento S3 |
| `web/` | Front em React com TypeScript |
| `demo/` | A pilha da demonstração: compose, painel e acervo pequeno do simulador |

## Testes

```
python -X utf8 -m pytest ia -q -p no:cacheprovider
```

Os do back estão em `backend/README.md`, e os do front em `web/LEIA.md`.

## De onde veio este código

O time escreveu este código a partir de 08/11/2026, depois da abertura do Hack Brasil, em ramos do
repositório privado do projeto. Aquele repositório guarda também material que não pode ser público, como
anotações internas e documentos de trabalho. Por isso o código foi trazido para cá sem o histórico do git.

## Time

João Otávio Turatti, Arthur Flávio e Kristen Pavarine.

## Licença

GNU Affero General Public License, versão 3. Veja `LICENSE`.
