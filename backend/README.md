# Sanduleak: back-end da aplicação

API em .NET 10 (ASP.NET Core Minimal APIs, PostgreSQL 17 com RLS forçada, armazenamento S3) que é a única porta do app.
Fala com o motor de IA do João pelo contrato do módulo de ingestão (seção 8 do desenho da camada de IA).
Só dado fictício até a seção 18 da estrutura-backend v3 ser cumprida.

Desenho: `docs/desenho-backend.html`. Planos: `docs/plano-1-fundacao-e-poc.html`, `docs/plano-2-demo-day.html`,
`docs/plano-3-antes-do-piloto.html` (os três concluídos). Relatório completo, com estrutura, decisões e guia de teste:
`docs/relatorio-backend.html` (abre offline no navegador; para PDF, imprima numa pasta fora do repositório).

## Subir local

1. Copie `.env.exemplo` para `deploy/.env` e preencha (senhas e o `INGESTAO_CODIGO`). O arquivo fica fora do git.
2. Suba o simulador do motor, na pasta do pacote do João, com o mesmo código:
   `INGESTAO_CODIGO=<o mesmo do deploy/.env> python -m ia.simulador --porta 8120 --velocidade 20`
3. `docker compose -f deploy/compose.yaml --env-file deploy/.env up -d --build`
4. API em `http://localhost:8080/api/v1`; contrato OpenAPI em `http://localhost:8080/openapi/v1.json`.
5. Avisos (link de entrada, códigos, convites) caem em `deploy/caixa-de-saida/`, que simula o e-mail e o SMS.
6. Conta de revisor do time (só por comando):
   `docker compose -f deploy/compose.yaml --env-file deploy/.env run --rm api criar-revisor <email> <celular>`.
   O revisor entra pelo login normal e decide vínculos e selos em `/review`.

## Testar à mão

- Postman: importe `docs/postman/sanduleak.postman_collection.json` (53 requisições, cada uma com guia de teste).
  Para gerar de novo: `python docs/postman/gerar_colecao.py`.
- Arquivo `.http` (VS Code REST Client ou Rider): `docs/requisicoes.http`.
- Conferência automática do caminho inteiro contra a pilha de pé: `python docs/roteiro/conferir_ponta_a_ponta.py`
  (imprime OK ou FALHOU por passo).

## Testes automatizados

Precisam do Docker de pé (PostgreSQL e SeaweedFS reais em contêiner).

```
dotnet build -warnaserror
dotnet test
dotnet format --verify-no-changes
```

O teste contra o simulador roda só com `INGESTAO_URL`, `INGESTAO_CODIGO` e `INGESTAO_LAUDO` definidos.
Para revisar ou gerar testes, use o agente `test-guardian` (`.claude/agents/test-guardian.md`).
