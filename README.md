# Sanduleak

Histórico de saúde da criança que precisa de vários cuidados ao mesmo tempo. O laudo de exame enviado pela
família ou pela profissional é lido por IA, conferido por código e por uma pessoa, e vira curva. O sistema
mostra e nunca indica: não diz se um valor é bom ou ruim nem recomenda nada.

Projeto inscrito no Hack Brasil 2026, trilha Saúde & bem-estar. Em desenvolvimento. Todo dado deste
repositório é fictício, e nenhum documento real de saúde entrou no sistema.

## Comece por aqui

- **Só quer ver funcionando?** Abra `https://demo.sanduleak.org/demo/entrar/mae`: entra no aplicativo sem
  cadastro, com dados fictícios.
- **Quer rodar na sua máquina?** São poucos comandos, em "Como rodar em 5 minutos".
- **Quer ler o código?** O produto está em quatro pastas: `web/` (telas), `backend/` (API e banco), `ia/`
  (motor de leitura e caixa isolada) e `demo/` (a pilha da demonstração). `site/` é a página do projeto.
- **O que é apoio, e pode ficar para depois:** `poc/` (laudos fictícios e registros das medições, que os
  testes do motor leem; é quase todo o peso do repositório), `infra/` (nuvem da prova de conceito),
  `web/maquetes/` (desenhos das telas) e `identidade/` (marca).

## No ar

| Endereço | O que é | Onde está o código |
|---|---|---|
| `https://sanduleak.org` | Página do projeto, em português, inglês e espanhol, com a política de privacidade | `site/`, servida por `demo/producao/pagina.caddy` |
| `https://demo.sanduleak.org/demo/` | Aplicativo da demonstração, com telas, API, banco e permissões de verdade | `web/`, `backend/`, `demo/` |
| `https://demo.sanduleak.org/demo/entrar/mae`, `https://demo.sanduleak.org/demo/entrar/profissional` e `https://demo.sanduleak.org/demo/entrar/escola` | Entrada sem cadastro: cada endereço reserva um acesso fictício e abre o aplicativo já dentro da conta, sem link nem código | `demo/painel/entrada.py`, `demo/painel/servidor.py` |
| `https://demo.sanduleak.org/demo/guia/` | Guia da demonstração, com formulário de opinião | `demo/painel/` |
| `https://sanduleak.org/como-testar.html` | Roteiro de teste, para pessoas e para agentes | `demo/producao/como-testar/`, gerada por `demo/producao/pos_montagem.py` |

## Experimente

**Sem cadastro.** Abra um destes endereços e você já entra no aplicativo, numa conta fictícia:

- `https://demo.sanduleak.org/demo/entrar/mae`
- `https://demo.sanduleak.org/demo/entrar/profissional`
- `https://demo.sanduleak.org/demo/entrar/escola`

Cada endereço reserva um acesso novo, com outra criança fictícia. Esse atalho existe só na demonstração
(ver `SEGURANCA.md`).

**Pelo caminho de quem usa.** Abra `https://demo.sanduleak.org/demo/` e clique em começar. Você recebe um
acesso só seu, com três contas (a mãe, a profissional e a escola) e uma criança fictícia que já tem dois
laudos no histórico. Os códigos de entrada, que no produto chegariam por e-mail ou SMS, aparecem na própria
página da demonstração. É o caminho para ver a mesma criança pelas três contas.

1. Entre como a mãe ou como a profissional.
2. Baixe um dos laudos de exemplo e envie.
3. Veja a leitura, confira os itens em dúvida e veja a curva de cada exame.
4. Entre como a escola: ela vê o cartão da criança e o aviso da profissional, e nunca vê exames.

O guia da demonstração está em `https://demo.sanduleak.org/demo/guia/`, e o passo a passo completo em
`https://sanduleak.org/como-testar.html`.

## O que é real e o que é simulado

| Parte | No aplicativo da demonstração |
|---|---|
| Telas, back, banco, armazenamento, permissões e registro de acessos | Reais |
| Leitura do laudo pela IA | Gravada: o simulador devolve, pelo mesmo contrato do serviço real, as leituras que o motor de verdade fez antes nesses mesmos laudos fictícios |
| Conferência por código dos valores lidos | Real, aplicada sobre a leitura gravada |
| E-mail e SMS | Simulados: as mensagens caem numa pasta, e a página da demonstração mostra os códigos |
| Entrada sem cadastro | Atalho só da demonstração: o painel pede o link, lê o link e o código nessa pasta e entrega a sessão. No produto, a entrada é por link e código |

O motor de verdade está todo neste repositório, com os testes: a caixa isolada que abre cada PDF numa máquina
virtual nova e sem rede (`ia/caixa/`), a leitura com o modelo aberto e as conferências (`ia/leitura/`) e o
módulo de ingestão que comanda as duas (`ia/modulo/`). Ele não fica ligado na demonstração porque precisa de
placa de vídeo. A demonstração e o simulador só aceitam os laudos fictícios da lista do projeto, de propósito:
o sistema recusa qualquer outro arquivo para que nenhum dado real de saúde entre aqui.

## O que a página descreve e o que o código tem

A página `sanduleak.org` apresenta o produto que o time está construindo, com telas que são ilustrações. Esta
tabela diz, recurso por recurso, o que já tem código aqui.

| Recurso da página | Situação | Onde |
|---|---|---|
| Envio de laudo em PDF | Feito, na API e na tela | `backend/src/Sanduleak.Core/Modules/Documents/Enviar/`, `web/src/telas/enviar/` |
| Envio por foto, que vira PDF no celular | Ainda não. A tela aceita só PDF. O motor já endireita a foto de papel que vem dentro de um PDF, antes de ler | `web/src/telas/enviar/textos.ts`, `ia/leitura/imagem.py`, `poc/preparo/endireitar.py` |
| Leitura do exame pela IA, com conferência por código e por pessoa | Feito, do motor à tela | `ia/leitura/`, `ia/modulo/`, `backend/src/Sanduleak.Core/Modules/Exams/`, `web/src/telas/enviar/Conferir.tsx` |
| Curva de cada exame | Feito, na API e na tela. O gráfico desenha só os valores: a faixa de referência do laudo não é pintada | `backend/src/Sanduleak.Core/Modules/Exams/Serie/`, `web/src/telas/exames/` |
| Linha do tempo | Feito para laudos de exame, observações e avisos. A leitura de relatórios de terapia ainda não foi escrita | `backend/src/Sanduleak.Core/Modules/Timeline/`, `web/src/telas/linha-do-tempo/` |
| Avisos para a equipe, com "ciente" | Feito na API; na tela, na visão da escola | `backend/src/Sanduleak.Core/Modules/Alerts/`, `web/src/telas/escola/` |
| Visão da escola e observação da escola | Feito, na API e na tela | `backend/src/Sanduleak.Core/Modules/School/`, `web/src/telas/escola/` |
| Convites, níveis de acesso e link de 24 horas | Feito na API, com testes. Ainda sem tela | `backend/src/Sanduleak.Core/Modules/Access/`, `backend/tests/Sanduleak.IntegrationTests/Access/` |
| Mais de um responsável no mesmo histórico | Feito na API, com testes. Ainda sem tela | `backend/src/Sanduleak.Core/Modules/Children/SegundoResponsavel/` |
| Registro de acessos | Feito na API, em cadeia de hash conferida todo dia. Ainda sem tela | `backend/src/Sanduleak.Core/Modules/Audit/`, `backend/src/Sanduleak.Worker/AuditVerificationService.cs` |
| Baixar o histórico | Parcial: cópia limpa de cada documento e a linha do tempo em PDF | `backend/src/Sanduleak.Core/Modules/Downloads/` |
| Resumo com diagnósticos, medicações e alergias | Ainda não. Hoje existe um texto livre "sobre a criança", escrito pela família | `backend/src/Sanduleak.Core/Modules/Children/SobreACrianca/` |
| Listas da turma para a escola (cozinha, educação física, urgência) | Ainda não | |
| Entrar sem cadastro, na demonstração | Feito no painel da demonstração, com testes. Não existe no back | `demo/painel/entrada.py`, `demo/painel/testes/test_entrada.py` |
| Guia da demonstração | No painel da demonstração | `demo/painel/` |
| Lista de espera | Formulário do Google, fora deste repositório | |

## O que entrou na final do Hack Brasil (12/12/2026)

O aplicativo, o servidor e o motor de leitura são os da fase on-line, sem mudança. O painel da demonstração
mudou. Na final entraram:

- **A página do projeto em `site/`, com a seção "O que já dá para abrir hoje".**
- **Camada para buscadores e para modelos de linguagem**: `site/robots.txt`, `site/sitemap.xml`,
  `site/llms.txt`, a versão em Markdown de cada página (`site/index.md`) e dados estruturados em JSON-LD.
  Quem gera é `demo/producao/pos_montagem.py`.
- **O roteiro de teste** para pessoas e para agentes (`https://sanduleak.org/como-testar.html`), com o
  texto em `demo/producao/como-testar/`.
- **A entrada sem cadastro e o guia, no painel da demonstração** (`demo/painel/`), com testes
  (`demo/painel/testes/test_entrada.py`).
- **O Caddy da página e os roteiros de publicação**: `demo/producao/pagina.caddy`, com cabeçalhos de cache e
  de segurança, `demo/producao/publicar-pagina.sh`, que publica a página, e
  `demo/producao/atualizar-painel.sh`, que atualiza só o painel e volta à imagem anterior se a conferência
  falhar.
- **Documentação**: este README, `ARQUITETURA.md`, `SEGURANCA.md` e o modelo de variáveis `demo/.env.exemplo`.

## Arquitetura

```
                        navegador
                            |
                         HTTPS
                            v
   +---------------------------------------------------+
   |  Caddy (única porta publicada)                    |
   |    /        -> front em React, arquivos estáticos |
   |    /api/*   -> API                                |
   |    /demo*   -> painel da demonstração             |
   +---------------------------------------------------+
        |                    |
        v                    v
   +---------+        +-------------------+        +--------------------------+
   | painel  |        | API (.NET 10)     | -----> | módulo de ingestão       |
   | Python  |        | sessão, matriz de |  HTTP  | (na demo: o simulador)   |
   +---------+        | acesso, registro  | Bearer |   caixa isolada: abre o  |
        |             +-------------------+        |   PDF em VM sem rede     |
        | lê                |          |           |   leitura: modelo aberto |
        v                   v          v           |   e conferências         |
   +----------------+  +----------+ +------+       +--------------------------+
   | caixa de saída |  | Postgres | |  S3  |                    ^
   | (e-mail e SMS  |  | 17, RLS  | |      |                    |
   |  simulados)    |  +----------+ +------+                    |
   +----------------+       ^                                   |
        ^                   |                                   |
        +------ worker (.NET): acompanha a leitura, despacha ---+
                avisos e confere a cadeia do registro
```

O mesmo Caddy serve a página do projeto, que é só arquivo estático. O desenho completo, com as decisões e os
pontos fracos conhecidos, está em `ARQUITETURA.md`.

## Requisitos

| Para | Precisa de |
|---|---|
| Subir a demonstração | Docker com Compose e Python 3.10 ou mais novo |
| Ver a página | Só um navegador, ou `python -m http.server` (ver `demo/producao/LEIA.md`) |
| Testes do motor (`ia/`) e do painel | Python 3.10 ou mais novo e os pacotes de `demo/requirements-dev.txt` |
| Testes do back | SDK do .NET 10 (`backend/global.json`) e Docker de pé |
| Front em desenvolvimento | Node 22.22.2, 24.15 ou 26 em diante (`web/LEIA.md`) |
| Motor de verdade | Linux com KVM (a caixa usa Firecracker) e placa de vídeo; ver `ia/caixa/montagem/` e `infra/poc-gcp/` |

## Como rodar em 5 minutos

```
git clone --depth 1 --filter=blob:none --sparse https://github.com/otavioturatti/sanduleak
cd sanduleak
git sparse-checkout set --no-cone '/*' '!/poc/laudos-sinteticos/' '!/poc/testes/'
python demo/gerar_env.py --local
docker compose -f demo/compose.yaml --env-file demo/.env up -d --build
```

O clone acima deixa de fora `poc/laudos-sinteticos/` e `poc/testes/`, que somam cerca de 370 MB de laudos
fictícios e registros de medição. A pilha da demonstração não usa essas duas pastas. Os testes do motor, em
`ia/`, usam: para rodá-los, traga tudo com `git sparse-checkout disable` ou com um `git clone` comum.

Depois, abra `http://localhost:8080/demo/`. Na primeira subida, o painel leva alguns minutos para preparar os
acessos. O `demo/gerar_env.py` grava `demo/.env` com segredos novos e aleatórios e nunca sobrescreve um arquivo que
já existe.

Para conferir o caminho inteiro com a pilha de pé:

```
docker compose -f demo/compose.yaml --env-file demo/.env exec -T painel python - < demo/conferir_demo.py
```

Para desligar e apagar os dados: `docker compose -f demo/compose.yaml --env-file demo/.env down -v`.

Só o back, para usar com Postman ou com o arquivo `.http`: `backend/README.md`. Só o front, com o servidor
falso: `web/LEIA.md`. Só a página: `python -m http.server 8080 --directory site`.

## Variáveis de ambiente

Nenhum segredo fica no repositório. O modelo está em `demo/.env.exemplo`, e `demo/gerar_env.py` gera o
arquivo de verdade.

| Variável | Para que serve | Quem usa |
|---|---|---|
| `SENHA_ADMIN` | Superusuário do Postgres, só na criação do banco | postgres |
| `SENHA_OWNER` | Papel dono das tabelas, só nas migrações | migrar |
| `SENHA_APP` | Papel da API, sujeito às políticas de linha | api |
| `SENHA_WORKER` | Papel do worker | worker |
| `SENHA_REVIEW` | Papel da fila de revisão do time | api |
| `SENHA_AUDIT` | Papel que só lê o registro de acessos | worker |
| `S3_ACCESS_KEY`, `S3_SECRET_KEY` | Credencial do armazenamento | s3, api |
| `INGESTAO_CODIGO` | Código que a API e o worker mandam ao módulo de ingestão | api, worker, simulador |
| `CHAVE_DE_INDICE` | Chave do índice de contato dos convites (HMAC-SHA-256) | api |
| `AMBIENTE` | `Development` na sua máquina, `Production` com domínio | api |
| `ORIGEM` | Origem aceita em todo pedido que muda dado | api, painel |
| `COOKIE_SEGURO` | `true` com HTTPS; `false` só fora de produção | api |
| `SITE` | Endereço que o Caddy serve (`http://:80` ou o domínio) | caddy |
| `PORTA_HTTP`, `PORTA_HTTPS` | Portas publicadas | caddy |
| `LIMITE_LOGIN` | Pedidos de entrada por minuto | api |
| `PAINEL_ALVO` | Quantos acessos o painel mantém preparados | painel |
| `REVISOR_EMAIL`, `REVISOR_CELULAR` | Conta fictícia de revisor que o painel usa | revisor, painel |
| `EXTRAS_CADDY` | Opcional: pasta com outros sites do Caddy (a página do projeto) | caddy |

## Testes

```
python -m pip install -r demo/requirements-dev.txt
python -X utf8 -m pytest ia -q -p no:cacheprovider            # motor, contrato e simulador
python -X utf8 -m pytest demo/painel -q -p no:cacheprovider   # painel da demonstração
```

Os do back (`dotnet test`, com o Docker de pé) estão em `backend/README.md`, e os do front (`npm test` e
`npm run e2e`) em `web/LEIA.md`.

## Segurança

O resumo, com o que o projeto faz e o que ainda não faz, está em `SEGURANCA.md`. Em uma frase: toda rota com
dado de criança passa por um filtro único de permissão, com uma segunda barreira no banco, e cada acesso fica
num registro em cadeia de hash. O sistema ainda não passou por auditoria externa e só roda com dado fictício.

## Separação de ambientes

O que existe só para a demonstração, e o que separa cada coisa da produção:

| Só na demonstração | Onde está | O que separa |
|---|---|---|
| Painel de acessos, entrada sem cadastro e guia | `demo/painel/` | É um serviço que só existe em `demo/compose.yaml`. O compose do back (`backend/deploy/compose.yaml`) não tem painel, e a API não tem rota de atalho: a entrada dela é sempre por link e código |
| E-mail e SMS simulados | pasta que o painel monta só para leitura | A entrada sem cadastro só funciona porque o painel lê o link e o código nessa pasta. Onde o aviso sai por e-mail ou SMS de verdade, ele não tem o que ler |
| Leitura gravada | `ia/simulador/` e `demo/acervo/` | O simulador responde pelo mesmo contrato do motor de verdade e só aceita os laudos fictícios da lista do projeto; qualquer outro arquivo é recusado |
| Servidor falso do front | `web/duplo/` | Usado nos testes e no desenvolvimento do front |
| Dados | toda a pilha | Só dado fictício. O que falta para dado real está em `SEGURANCA.md`, em "O que o projeto ainda não faz" |

Limite conhecido: essa separação é de implantação e de configuração, não uma trava no código. Quem subisse o
`demo/compose.yaml` num ambiente de produção teria a entrada sem cadastro ligada. Por isso a pilha da
demonstração recusa todo arquivo que não seja da lista de laudos fictícios.

O inventário completo dos atalhos, com arquivo e linha, está em `SEGURANCA.md`, e o que dá para conferir
sem subir nada é conferido por teste em `demo/painel/testes/test_fronteira.py`.

## Como está organizado

| Pasta | O que tem |
|---|---|
| `site/` | A página do projeto (`sanduleak.org`): as páginas servidas, estáticas, em três línguas |
| `web/` | Front em React com TypeScript. `web/maquetes/` são os desenhos aprovados antes do código; `web/duplo/` é o servidor falso dos testes |
| `backend/` | API e worker em .NET 10, com PostgreSQL e armazenamento S3 |
| `ia/` | Motor de leitura: caixa isolada, leitura, módulo de ingestão, contrato e simulador |
| `demo/` | A pilha da demonstração: compose, Caddy, painel e o acervo pequeno do simulador. `demo/painel/` tem a entrada sem cadastro e o guia. `demo/producao/` tem o `atualizar-painel.sh` e o que serve e publica a página: `pagina.caddy`, `publicar-pagina.sh` e `pos_montagem.py`, que gera `robots.txt`, `sitemap.xml`, `llms.txt`, os `.md` e a página "Como testar" (roteiro em `demo/producao/como-testar/`) |
| `infra/` | Código de nuvem da prova de conceito do motor (OpenTofu e roteiros). `infra/poc-gcp/maquina/tarefas/` guarda o roteiro de cada rodada, como registro |
| `poc/` | Laudos fictícios, gerador, medidores e os registros das rodadas de teste da leitura |
| `identidade/` | Marca, fontes e cores |

Os códigos `D17`, `D75` e parecidos nos comentários são números do registro de decisões do time, que não é
público.

## Limites conhecidos

- O aplicativo da demonstração não roda o motor de IA: a leitura é gravada, e só os laudos fictícios da lista
  são aceitos.
- A entrada sem cadastro existe só na demonstração. No produto, a entrada é por link e código.
- E-mail e SMS não são enviados. As mensagens caem numa pasta.
- A tela aceita só PDF. Foto pelo celular ainda não entra.
- Convites, níveis de acesso, link de visita, segundo responsável e registro de acessos existem na API, sem
  tela.
- A leitura cobre laudos de exame. Relatórios de terapia ainda não são lidos.
- O limite de pedidos vale só para as rotas de entrada e, atrás do Caddy, não separa um visitante do outro.
- Não há integração contínua neste repositório. Os testes rodam na máquina de quem desenvolve.
- O OpenTofu publicado aqui cobre a prova de conceito do motor. O da máquina da demonstração não está neste
  repositório.
- O sistema não passou por auditoria de segurança externa, e as obrigações legais para receber dado real de
  saúde de criança ainda não foram cumpridas. Por isso, só dado fictício.

## De onde veio este código

O time escreveu este código a partir de 08/11/2026, depois da abertura do Hack Brasil, em ramos do
repositório privado do projeto. Aquele repositório guarda também material que não pode ser público, como
anotações internas e documentos de trabalho. Por isso o código foi trazido para cá sem o histórico do git.

## Time

João Otávio Turatti, Arthur Flávio e Kristen Pavarine.

## Licença

GNU Affero General Public License, versão 3. Veja `LICENSE`.
