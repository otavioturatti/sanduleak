# Arquitetura

Este documento descreve como as partes do Sanduleak se ligam, por que foram separadas assim e onde estão os
pontos fracos que o time conhece. Vale para o código deste repositório. O sistema está em desenvolvimento e só
roda com dado fictício.

## As partes

| Parte | Tecnologia | Pasta | Papel |
|---|---|---|---|
| Proxy | Caddy 2.10 | `demo/Caddyfile`, `demo/caddy.Dockerfile` | Única porta publicada. Serve o front, encaminha `/api/*` à API e `/demo*` ao painel, cuida do HTTPS |
| Front | React 19, TypeScript, Vite | `web/` | Telas. Fala só com `/api/v1`, na mesma origem |
| API | .NET 10, Minimal APIs | `backend/src/Sanduleak.Api`, `backend/src/Sanduleak.Core` | Única porta do aplicativo para os dados: sessão, permissão, registro de acessos |
| Worker | .NET 10 | `backend/src/Sanduleak.Worker` | Acompanha as leituras em andamento, despacha avisos, confere a cadeia do registro |
| Banco | PostgreSQL 17 | `backend/deploy/postgres/`, migrações em `backend/src/Sanduleak.Core/Data/Migrations` | Dados, com políticas de linha e um papel por serviço |
| Armazenamento | SeaweedFS, interface S3 | `backend/deploy/seaweedfs/` | Provas de vínculo enviadas na criação do histórico (`backend/src/Sanduleak.Core/Modules/Children/BondProofs.cs`): até 10 MB cada, tipo conferido pela assinatura do arquivo, guardadas sem abrir e sem o nome |
| Módulo de ingestão | Python | `ia/modulo/` | Recebe o PDF, comanda a caixa e a leitura, devolve o resultado pelo contrato |
| Caixa isolada | Python, máquina virtual Firecracker | `ia/caixa/` | Abre cada PDF numa máquina virtual nova, sem rede, e devolve só imagens |
| Leitura | Python, modelo aberto | `ia/leitura/` | Lê os valores das imagens e aplica as conferências por código |
| Simulador | Python, só biblioteca padrão | `ia/simulador/` | Devolve leituras gravadas pelo mesmo contrato; é o que roda na demonstração |
| Painel | Python, só biblioteca padrão | `demo/painel/` | Entrada da demonstração: prepara acessos fictícios e mostra os códigos. Tem a entrada sem cadastro (`demo/painel/entrada.py`), que abre a sessão pelas mesmas rotas de entrada da API, e o guia da demonstração |
| Página do projeto | HTML estático | `site/`, `demo/producao/` | A página `sanduleak.org`. Servida pelo mesmo Caddy (`demo/producao/pagina.caddy`). `demo/producao/pos_montagem.py` gera `robots.txt`, `sitemap.xml`, `llms.txt`, os `.md` e a página do roteiro de teste |

## O caminho de um laudo

```
1. família ou profissional escolhe o PDF        web/src/telas/enviar/
2. POST /api/v1/children/{id}/documents         Modules/Documents/Enviar/EnviarDocumento.cs
     a API confere a sessão, a permissão e o tamanho (até 50 MB)
     a API não abre nem guarda o arquivo: repassa os bytes
3. módulo de ingestão aceita e devolve um protocolo            ia/modulo/
     a caixa abre o PDF numa máquina virtual sem rede          ia/caixa/
     a leitura extrai os valores e marca o que ficou em dúvida ia/leitura/
4. o worker consulta o protocolo até a leitura terminar        Sanduleak.Worker/IngestionPollingService.cs
5. quem enviou confere os itens em dúvida                      Modules/Exams/Decidir/, web/src/telas/enviar/Conferir.tsx
6. o valor conferido entra na curva e na linha do tempo        Modules/Exams/Serie/, Modules/Timeline/
```

No roteiro acima, os caminhos que começam por `Modules` ficam em `backend/src/Sanduleak.Core/`, e o que começa por `Sanduleak.Worker`, em `backend/src/`.

## Decisões que sustentam o desenho

- **Uma origem só.** O Caddy serve o front e a API no mesmo endereço. O back não tem CORS, o cookie da sessão
  é `SameSite=Strict`, e todo método que muda dado exige o cabeçalho `Origin` igual à origem configurada
  (`backend/src/Sanduleak.Api/Seguranca/OriginCheckMiddleware.cs`).
- **Monólito em módulos.** O back é um projeto só (`Sanduleak.Core`), dividido em módulos (`Access`, `Alerts`,
  `Audit`, `Children`, `Documents`, `Downloads`, `Exams`, `Identity`, `Ingestion`, `Notifications`, `Review`,
  `School`, `Timeline`). As fronteiras entre módulos são conferidas por teste
  (`backend/tests/Sanduleak.UnitTests/ArchitectureTests.cs`).
- **Permissão em duas barreiras.** A primeira é o filtro `RequireChild`, aplicado a toda rota com dado de
  criança: resolve a criança no servidor, consulta a matriz de permissões e grava o registro na mesma
  transação da ação. A segunda são as políticas de linha do banco, que valem mesmo se o código errar.
- **Um papel de banco por serviço.** A API, o worker, a fila de revisão e o leitor do registro entram com
  papéis diferentes, nenhum com superusuário. O papel dono das tabelas só é usado pelo passo de migração.
- **A API nunca abre o arquivo.** PDF é formato de ataque. Quem abre é a caixa, numa máquina virtual
  descartável e sem rede. A API confere o tamanho e repassa; a conferência do conteúdo é do módulo de ingestão.
- **O motor atrás de um contrato.** A API só conhece o contrato do módulo de ingestão (`ia/contrato/`). Por
  isso o simulador substitui o motor na demonstração sem mudar uma linha do back.
- **Avisos por caixa de saída.** O que seria e-mail ou SMS é gravado numa tabela na mesma transação do fato e
  despachado depois pelo worker (`backend/src/Sanduleak.Core/Modules/Notifications/Outbox.cs`). Hoje o único remetente grava em arquivo.
- **Chamada lenta fora da transação.** O envio ao motor pode levar minutos. A API fecha a decisão de acesso
  numa transação curta, faz a chamada sem conexão presa e grava o resultado noutra transação curta.
- **Front com contrato conferido por esquema.** Toda resposta da API passa por um esquema antes de chegar à tela
  (`web/contrato/`, `web/src/api/http.ts`).

## Onde cada coisa é configurada

| O quê | Onde |
|---|---|
| Segredos e endereços da demonstração | `demo/.env`, gerado por `demo/gerar_env.py` (modelo em `demo/.env.exemplo`) |
| Ligações entre os serviços | `demo/compose.yaml` |
| Rotas do proxy e cabeçalhos | `demo/Caddyfile` |
| Página do projeto: cabeçalhos, cache e tipos | `demo/producao/pagina.caddy` (como entra no ar: `demo/producao/LEIA.md`) |
| Atualizar só o painel no ar, com volta se a conferência falhar | `demo/producao/atualizar-painel.sh` |
| Back sozinho, para desenvolvimento | `backend/deploy/compose.yaml` e `backend/.env.exemplo` |
| Front contra o back, em desenvolvimento | `web/ambiente/compose.front.yaml` e `web/vite.config.ts` |
| Nuvem da prova de conceito do motor | `infra/poc-gcp/tofu/` |

## Pontos fracos conhecidos

- **Uma máquina só.** Na demonstração, tudo roda num único servidor, com um Postgres e um armazenamento sem
  réplica e sem rotina de cópia de segurança.
- **Sem verificação de saúde por serviço.** Só o Postgres tem. A API não expõe rota de saúde, e o compose não
  sabe quando API, worker, simulador ou painel pararam de responder.
- **O limite de pedidos não enxerga o visitante.** A API conta pelo endereço da conexão, que atrás do Caddy é
  sempre o do proxy. O limite existe, mas vale para todos somados.
- **A entrada sem cadastro é um atalho da demonstração.** O painel entra pelas rotas de entrada da API e lê
  o link e o código na pasta que simula o e-mail e o SMS. Só funciona onde essa pasta existe, e todas as
  entradas contam juntas no limite de pedidos de entrada da API (`SEGURANCA.md`).
- **Fila por consulta periódica.** O worker pergunta ao módulo de ingestão de tempos em tempos. Serve para o
  volume de hoje; com volume maior pede fila de mensagens.
- **Motor fora da demonstração.** O caminho com o motor de verdade foi testado na prova de conceito
  (`infra/poc-gcp/`, `poc/testes/`), e não na pilha que está no ar.
- **Telas atrás da API.** Convites, níveis de acesso, link de visita e registro de acessos estão na API, com
  testes, e ainda não têm tela.
- **Infraestrutura como código parcial.** O OpenTofu publicado aqui cobre a prova de conceito do motor. O da
  máquina da demonstração não está neste repositório.
- **Sem integração contínua.** Os testes rodam na máquina de quem desenvolve.
- **Configuração em mais de um lugar.** Há um compose para a demonstração e outro para o back sozinho, com
  uma sobreposição para o front.
