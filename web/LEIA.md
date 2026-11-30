# Front do produto

**Estado em 29/11/2026:** as telas dos cinco fluxos estão escritas, juntas, e rodam com o servidor falso (`npm run dev` e `npm run duplo`): entrar e crianças, linha do tempo, enviar e conferir, exames e escola. Os roteiros de ponta a ponta rodam contra o servidor falso, um arquivo por vez, no computador e no telefone, e `e2e/travessia.spec.ts` atravessa o produto inteiro (a médica confere a cena e vê o valor em Exames, a mãe vê o laudo, a escola não vê nada disso). O front ainda não foi ligado no back de verdade: o caminho existe (abaixo, "Front e back juntos"), mas nenhum fluxo de tela foi conferido contra ele. O plano do código e os contratos entre as partes estão em `src/LEIA.md`; as maquetes aprovadas, em `maquetes/`.

O front de 21/11/2026, feito sobre dados simulados, foi recusado e apagado desta pasta. Ele continua no histórico do git (commit `7dcc9c6`). Dele ficaram só as ferramentas: a configuração do Vite e dos testes, os scripts, a formatação de datas e números (`src/dominio/formatar.ts`) e a matemática das curvas de exame (`src/dominio/curva/`).

As maquetes foram aprovadas pelo Arthur em 28/11/2026. Tela nova ou mudança de cara continua passando por maquete antes do código.

## Como rodar

Precisa de Node 22.22.2 ou mais novo na linha 22, 24.15 ou mais novo na linha 24, ou Node 26 em diante (exigência do `jsdom`). Conferido com o Node 26.13.1.

```
cd web
npm install
npm run dev
```

**No PowerShell do Windows, use `npm.cmd`** (`npm.cmd install`, `npm.cmd run dev`): o `npm` sozinho chama o `npm.ps1`, que a política de execução do Windows costuma bloquear. No Git Bash, `npm` funciona.

Abra `http://localhost:5173` (por `127.0.0.1` o back real recusa a origem). A porta é fixa: se estiver ocupada, o Vite para em vez de trocar de porta.

Pedidos para `/api` vão para `http://127.0.0.1:8180`, que é a porta do servidor falso: rode `npm run duplo` em outra janela. Os dois juntos são o aplicativo integrado local. Para falar com o back de verdade, veja "Front e back juntos", abaixo.

**Portas por variável de ambiente**, para vários agentes ou janelas rodarem ao mesmo tempo: `PORTA_FRONT` (padrão 5173) e `PORTA_DUPLO` (padrão 8180). O Vite (porta dele e alvo do proxy), o servidor falso (porta e origem aceita) e o Playwright (que sobe os dois) leem as mesmas. Exemplo no PowerShell: `$env:PORTA_FRONT='5181'; $env:PORTA_DUPLO='8181'; npm.cmd run duplo` e, em outra janela com as mesmas variáveis, `npm.cmd run dev`. No Git Bash: `PORTA_FRONT=5181 PORTA_DUPLO=8181 npx playwright test`.

**Entrar em desenvolvimento** (com o servidor falso): `http://localhost:5173/__duplo/entrar?pessoa=medica` abre a sessão da médica e leva à lista de crianças. As contas fictícias (`medica`, `familia`, `profissional`, `escola`, `nova`), os cenários de laudo e como voltar ao estado inicial estão em `src/api/LEIA.md`; o servidor falso inteiro, em `duplo/LEIA.md`. O Vite repassa `/__duplo` ao servidor falso só quando `SANDULEAK_API` não está definida.

| Comando | O que faz |
|---|---|
| `npm run dev` | Sobe o front em modo de desenvolvimento |
| `npm run build` | Confere os tipos e gera `dist/` |
| `npm run preview` | Serve o que está em `dist/` |
| `npm test` | Testes do Vitest em `src/`, `contrato/` e `duplo/` |
| `npm run duplo` | Sobe o servidor falso do back em `127.0.0.1:8180`, ou na `PORTA_DUPLO` (ver `duplo/LEIA.md`) |
| `npm run e2e` | Testes de ponta a ponta: sobe o servidor falso e o Vite sozinhos e roda `e2e/` nas duas telas. Cada teste falha com erro de script ou pedido para fora da origem. Não usa um servidor que já esteja de pé nas mesmas portas (ele teria outro estado, e os roteiros o reiniciariam): com a porta ocupada, para e avisa; use outras portas ou, de propósito, `E2E_REUSAR=1`. Contra o back real, ver "Front e back juntos" |
| `npm run tipos` | Confere os tipos em duas partes: `src/` e `contrato/` (`tsconfig.json`), depois `duplo/` e `e2e/` com os tipos do Node (`tsconfig.node.json`) |
| `npm run conferir-texto` | Falha se houver travessão em qualquer texto da pasta |
| `npm run conferir-regras` | Falha com sombra, degradê (fora do céu gerado), emoji, cor escrita à mão no CSS (fora de onde os tokens nascem) e palavra que interpreta valor em texto de tela ("alto", "baixo", "alterado", "normal", e também "fora da curva" e "estrelinha"). Cada exceção fica no próprio script, com o motivo |
| `npm run marca` | Copia de `../identidade/marca` e de `maquetes/` as fontes, os ícones, a marca, os tokens e o céu (ver `src/ui/LEIA.md`, no fim) |
| `npm run conferir-marca` | Falha se alguma cópia da marca estiver desatualizada. Texto é comparado sem olhar o fim de linha (clone do Windows com CRLF passa) |
| `npm run conferir-fonte` | Compara o contrato com o código do back na branch `origin/kristina`, lido pelo git: códigos de erro, rotas, estados do documento e se algum arquivo de origem mudou desde o commit marcado em `contrato/fonte.json`. Sem a branch no clone, avisa e não falha |
| `npm run conferir` | Roda `tipos`, `test`, `conferir-texto`, `conferir-regras`, `conferir-marca` e `conferir-fonte` em sequência e para na primeira falha |
| `npm run capturar -- <pasta>` | Com o `dev` rodando, executa os roteiros `.mjs` da pasta no Chrome e guarda capturas em `capturas/` (o formato do roteiro está no começo de `scripts/capturar.mjs`). Sem pasta, diz que não há o que capturar |
| `node scripts/capturar-telas.mjs [pasta]` | Com o servidor falso e o `dev` rodando (`PORTA_FRONT`, `PORTA_DUPLO`), entra com cada conta fictícia e captura todas as telas e estados principais, com a página inteira, em 1920 x 900, 1440 x 900, 1366 x 650 e 390 x 844, mais um `indice.txt` (arquivo, rota, conta, estado). Para revisar sem subir o aplicativo. Padrão: `capturas/revisao` |

Ainda não existem, e ficam para depois: a conferência de contraste (`conferir-contraste`) e a do portão das maquetes (`conferir-portao`, com a aprovação de cada maquete num arquivo em vez de só no texto).

**Fim de linha.** `web/.gitattributes` fixa LF em todo texto do front e marca fontes e imagens como binário. Um clone novo no Windows (com `core.autocrlf=true`) recebe LF; uma pasta clonada antes dele pode continuar com CRLF nos arquivos, o que o git normaliza no commit e o `conferir-marca` já não acusa.

## Front e back juntos

O back fica na pasta `backend/` das branches `kristina` e `dev` (na `arthur` não há `backend/`: use um clone ou uma worktree de uma delas). **O contrato do front está travado no commit `d4f1cdb` do back** (`contrato/fonte.json`): o `conferir-fonte` acusa qualquer arquivo de origem do back que mude depois dele. Em 29/11/2026 o contrato estava sendo regravado de `608967d` para `d4f1cdb`; enquanto isso, o `conferir-fonte` pode falhar.

Passo a passo, para quem tem Docker (no Windows, o Docker Desktop ligado):

1. Na pasta `backend/`: copie `.env.exemplo` para `deploy/.env` e preencha `SENHA_ADMIN`, `SENHA_OWNER`, `SENHA_APP`, `SENHA_WORKER`, `SENHA_REVIEW`, `SENHA_AUDIT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `INGESTAO_CODIGO` e `CHAVE_DE_INDICE` (o próprio arquivo diz como gerar cada uma). No Windows, grave o `.env` em UTF-8 **sem BOM** e com fim de linha LF: com BOM, a primeira variável chega com outro nome; com CRLF, os valores podem levar o fim de linha junto.
2. Suba o simulador do leitor de laudos, que fica fora deste repositório (pacote do João, `sanduleak-simulador`), com o mesmo código: `INGESTAO_CODIGO=<o mesmo do deploy/.env> python -m ia.simulador --porta 8120 --velocidade 20`. Sem ele, o envio funciona, mas nenhum laudo é lido. O simulador só lê os laudos fictícios da lista dele: o `laudo01` do servidor falso não está nela.
3. Ainda em `backend/`, suba a pilha com a sobreposição do front (origem `http://localhost:5173` e limite de entrada folgado): `docker compose -f deploy/compose.yaml -f <caminho deste repositório>/web/ambiente/compose.front.yaml --env-file deploy/.env up -d --build`. Espere `http://localhost:8080/api/v1` responder.
4. Em `web/`, com a porta 5173 livre (a origem que o back aceita é fixa): no PowerShell, `$env:SANDULEAK_API = "http://localhost:8080"; npm.cmd run dev`; no Git Bash, `SANDULEAK_API=http://localhost:8080 npm run dev`. Abra `http://localhost:5173`.
5. Para entrar: peça o link na tela de entrar, com o e-mail e o celular de uma conta. O back não manda e-mail nem SMS: o link e os códigos caem em `backend/deploy/caixa-de-saida/`. O atalho `/__duplo/entrar` não existe aqui.
6. Criar o histórico de uma criança precisa de um revisor do time aprovando o vínculo, e o revisor não tem tela no front: crie a conta com `docker compose -f deploy/compose.yaml --env-file deploy/.env run --rm api criar-revisor <email> <celular>` e decida pela API (`/review`; ver `backend/README.md`).
7. O interruptor `Documentos__ExigirValidacaoDocumentoFamilia` (D17) fica desligado. Ligado, o documento que a família envia só aparece depois de validado por `POST /documents/{id}/validate`, que nenhuma tela do front usa: a família e a profissional passam a ler "Não encontramos esta página".

Roteiros de ponta a ponta contra o back de verdade: com a pilha de pé (passos 1 a 3) e a 5173 livre, `E2E_BACK_REAL=1 npx playwright test e2e/porta.spec.ts e2e/fumaca.spec.ts --workers=1` (o Vite sobe apontando para `SANDULEAK_API`, padrão `http://localhost:8080`; o servidor falso não sobe). Todo roteiro que depende do servidor falso pula com `test.skip(backReal, ...)`; um que esqueça a guarda falha com a mensagem do atalho (`soNoServidorFalso`, em `e2e/apoio/duplo.ts`), em vez de um erro de rede. Em 29/11/2026, `e2e/enviar.spec.ts` e `e2e/cena-do-video.spec.ts` ainda não tinham a guarda. Contra o back de verdade, hoje, rodam só dois testes de `porta` (401 sem sessão e a checagem de origem) e o de `fumaca`, em cada tela.

Para voltar ao modo do roteiro do back e do Postman (origem `http://localhost:8080`, limite de 5 entradas por minuto), suba de novo só com o compose do back: `docker compose -f deploy/compose.yaml --env-file deploy/.env up -d`.

## Como está organizado

Mapa do front novo.

```
web/
  maquetes/    maquetes das telas, para aprovação antes do código
  contrato/    formato dos dados trocados entre front e back, tirado do código do back; fonte única dos tipos
  duplo/       servidor falso do back, para desenvolver e testar sem o servidor real
  ambiente/    sobreposição do compose para o front falar com o back real
  e2e/         testes de ponta a ponta com Playwright, no Chrome do sistema, em 1440 px e 390 px: um roteiro por fluxo, o arranjo de todas as telas e a travessia
  scripts/     conferências (texto, regras, marca), a cópia da marca e as capturas de tela
  src/
    api/       a única porta por onde as telas pegam dados: http.ts valida toda resposta pelo contrato, cliente.ts tem uma função por coisa que a tela faz
    textos/    os textos comuns da interface: situações, selos, erros (com os da escola, sem palavra de saúde), recusas, baixar, sessão
    dominio/   regras puras, sem tela: formatação, matemática das curvas e o envio (fases da tela, regras da conferência, quando consultar de novo)
    sessao/    quem está usando e com que perfil; hoje só o identificador do aparelho
    estilo/    cores, cantos, letras, movimento e base visual, tirados das maquetes aprovadas
    ui/        as peças do sistema do fio e a linguagem de interação (ver ui/LEIA.md) e a vitrine /pecas, só no desenvolvimento
    moldura/   a sessão, a guarda das rotas, a casa da criança (topo, navegação, doca), o carregando, as falhas e o baixar
    telas/     uma pasta por fluxo: entrar, criancas, linha-do-tempo, enviar, exames, escola
```

O nome do produto fica num lugar só: `src/config.ts`.

`src/dominio/curva/medir.ts` é um gancho de React que mede a largura de um elemento. Veio do front antigo sem mudança e o gráfico de Exames usa.

## Regras

- Só dado fictício. Nenhum dado real de saúde, nem em teste.
- Mostrar e nunca indicar: nada de aviso de valor alto ou baixo, cor de alterado ou faixa de referência pintada no gráfico. O eixo de valor das curvas sai só dos resultados. `npm run conferir-regras` confere as palavras.
- Sem sombra, degradê, emoji, ícone decorativo ou pílula; cor só pelos tokens. `npm run conferir-regras` confere.
- Textos em português do Brasil, sem travessão.

O registro do produto para o trabalho de interface está em `PRODUCT.md`.
