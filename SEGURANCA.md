# Segurança

O Sanduleak guarda dado de saúde de criança, e por isso este documento separa o que o código já faz do que
ainda falta. O sistema está em desenvolvimento, só roda com dado fictício e não passou por auditoria externa.

## Como avisar de uma falha

Fale com o time antes de publicar, pelo contato que está na página `https://sanduleak.org`. Diga o que
encontrou e como reproduzir. Não teste com dado real de ninguém.

## O que o projeto faz

### Segredos

- Nenhum segredo fica no repositório. `demo/gerar_env.py` gera senhas, chaves e códigos ao acaso e grava em
  `demo/.env`, que o `.gitignore` deixa de fora.
- O compose do back não sobe com variável de segredo vazia (`backend/deploy/compose.yaml`).
- A API recebe endereço e código do módulo de ingestão só por variável de ambiente.

### Entrada e sessão

- Não há senha. A pessoa entra por link enviado ao e-mail e por código enviado ao celular, e o aparelho novo
  pede confirmação (`backend/src/Sanduleak.Core/Modules/Identity/`).
- O token da sessão tem 256 bits aleatórios, e o banco guarda só o hash dele. A sessão pode ser derrubada na
  hora (`backend/src/Sanduleak.Core/Modules/Identity/SessionAuthHandler.cs`).
- O cookie é `HttpOnly` e `SameSite=Strict`. Em produção a API se recusa a subir sem `Secure`
  (`backend/src/Sanduleak.Api/Program.cs`).
- Os códigos de 6 dígitos são guardados com hash salgado por um segredo que não está no banco, comparados em
  tempo constante e com contagem de tentativas (`backend/src/Sanduleak.Core/Shared/Secrets.cs`).
- Ações sensíveis pedem um código a mais (`backend/src/Sanduleak.Core/Modules/Identity/Contracts/RequireStrongAuth.cs`).
- Aparelho compartilhado recebe sessão de 4 horas; os demais, de 30 dias.

### Quem pode ver o quê

- Toda rota com dado de criança passa pelo filtro `RequireChild`
  (`backend/src/Sanduleak.Core/Modules/Access/Contracts/RequireChildFilter.cs`). A criança é resolvida no servidor a partir da rota, e
  nunca confiada ao que o cliente manda.
- A decisão vem de uma matriz de 16 ações por 6 perfis (`backend/src/Sanduleak.Core/Modules/Access/Policy/PermissionMatrix.cs`),
  conferida célula a célula por teste. A escola nunca vê exame.
- Acesso negado responde 404, igual a recurso que não existe, e fica registrado.
- O banco repete a regra com políticas de linha. Os papéis da aplicação não são superusuário e não escapam
  das políticas (`backend/deploy/postgres/sql/01-papeis.sql`).
- Só cinco rotas dispensam sessão: pedir e confirmar o link de entrada, confirmar o aparelho, aceitar convite
  e abrir link de visita. Todas têm limite de pedidos.
- A conta de revisor do time só nasce por comando no servidor, nunca por rota.

### Pedidos forjados

- Front e API ficam na mesma origem; o back não tem CORS.
- Todo `POST`, `PUT`, `PATCH` e `DELETE` exige o cabeçalho `Origin` igual à origem configurada
  (`backend/src/Sanduleak.Api/Seguranca/OriginCheckMiddleware.cs`).

### Arquivos enviados

- O envio tem teto de 50 MB e exige `Content-Length`.
- A API não abre, não interpreta e não guarda o arquivo. O nome que veio do aparelho nunca é lido.
- No motor, cada PDF é aberto numa máquina virtual nova, sem rede, com perfis de seccomp e AppArmor
  (`ia/caixa/`). Da caixa saem só imagens.
- As provas de vínculo pedidas na criação do histórico aceitam só PDF, JPEG ou PNG, conferidos pela
  assinatura do arquivo e não pela extensão, com até 10 MB cada, e são guardadas sem o nome original
  (`backend/src/Sanduleak.Core/Modules/Children/BondProofs.cs`).
- A demonstração e o simulador recusam qualquer arquivo fora da lista de laudos fictícios.

### Registro de acessos

- Cada leitura, envio e negação vira uma linha num registro em cadeia de hash (`backend/src/Sanduleak.Core/Modules/Audit/AuditHash.cs`),
  gravada na mesma transação da ação.
- O worker confere a cadeia todo dia com um papel que só lê (`backend/src/Sanduleak.Worker/AuditVerificationService.cs`).
- O registro de sistema não recebe dado pessoal: o back não escreve dado em log, e o painel da demonstração
  tira o token da rota antes de registrar.

### Banco e consultas

- As consultas escritas à mão usam parâmetros, sem montar SQL com texto de quem pede.
- Contato usado em convite é guardado como índice HMAC-SHA-256 com chave de fora do banco.

### Contêineres e rede

- Só o Caddy publica porta. Banco, armazenamento, API, worker, simulador e painel ficam na rede interna.
- Nenhuma imagem usa `latest`. A API e o worker rodam em imagem sem shell e sem usuário root; os serviços em
  Python rodam como `nobody`.
- O Caddy manda `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` e `Referrer-Policy`, e esconde o
  cabeçalho `Server`. O painel da demonstração tem política de conteúdo estrita.
- O cliente HTTP da API para o módulo de ingestão não segue redirecionamento e tem prazo.
- O bloco do Caddy da página do projeto (`demo/producao/pagina.caddy`) manda `Strict-Transport-Security`,
  política de conteúdo que só aceita o que vem do próprio endereço e `Permissions-Policy` sem câmera,
  microfone nem localização. A página não carrega nada de fora.

### Entrada sem cadastro, só na demonstração

Os endereços `/demo/entrar/mae`, `/demo/entrar/profissional` e `/demo/entrar/escola` deixam o visitante dentro
do aplicativo sem link e sem código. Na demonstração, portanto, qualquer pessoa entra numa conta fictícia sem
provar quem é. É de propósito, e é um atalho do painel (`demo/painel/entrada.py`, `demo/painel/servidor.py`),
não uma rota do back:

- **Só na pilha da demonstração.** O painel é um serviço de `demo/compose.yaml`. O compose do back sozinho
  (`backend/deploy/compose.yaml`) não tem painel, e o back não ganhou rota nova: a entrada dele continua sendo
  por link e código.
- **Pelas mesmas rotas do aplicativo.** O painel faz os três pedidos que o aplicativo faz (pedir o link, abrir
  o link, enviar o código) e lê o link e o código na pasta que simula o e-mail e o SMS, que ele monta só para
  leitura. Onde o aviso sair por e-mail ou SMS de verdade, o painel não tem como ler nenhum dos dois.
- **Só dado fictício e só a conta daquele pedido.** A conta é uma das três de um acesso fictício que o painel
  reservou no mesmo pedido. Nada do que vem do navegador escolhe a conta.
- **O mesmo limite de acessos.** Vale o limite por endereço e por hora do botão de começar, com o mesmo
  estoque de acessos.
- **Cookie repassado como veio.** O painel entrega o cookie de sessão que a API mandou e recusa repassar
  cookie sem `HttpOnly`, sem `Path=/`, com `Domain` ou, em HTTPS, sem `Secure`.
- **Imagem, script ou pedido de fundo vindo de página de outro site é recusado**, para que não gaste acessos
  por baixo do pano. Uma página de outro site que abra o endereço dentro de um quadro (iframe) conta como
  navegação e passa: é um limite conhecido.

Limites dessa entrada: é um pedido GET que reserva um acesso, então um robô que siga o link gasta um acesso
do estoque até bater no limite por endereço; e, como o painel fala com a API de dentro da rede, todas as
entradas sem cadastro contam juntas no limite de pedidos de entrada da API. Com muita gente ao mesmo tempo, a
página pede para tentar de novo em um minuto.

Os testes estão em `demo/painel/testes/test_entrada.py`. O `demo/painel/` mudou na final do Hack Brasil. A
versão no ar é trocada com `demo/producao/atualizar-painel.sh`, que atualiza só o serviço do painel, confere
a página inicial e uma entrada de verdade, e volta à imagem anterior se a conferência falhar.

## Atalhos de desenvolvimento e de demonstração: inventário

O repositório tem rotas e peças que só existem para desenvolver ou para a demonstração. A tabela diz onde está
cada uma, o que a separa de uma implantação de verdade e se ela responde em `demo.sanduleak.org`. Em toda a
pilha da demonstração, só o Caddy publica porta (`demo/compose.yaml:147`). No bloco do aplicativo, ele só
encaminha `/api/*` para a API e `/demo*` para o painel (`demo/Caddyfile:13` e `demo/Caddyfile:17`), e o resto
é o front, em arquivos estáticos. A última linha do `demo/Caddyfile` importa blocos de uma pasta opcional,
usada para a página do projeto (`demo/producao/pagina.caddy`), que também é só arquivo estático.

O que dá para conferir sem subir nada é conferido por teste, em `demo/painel/testes/test_fronteira.py`: o
que o Caddy encaminha, quem publica porta, o ambiente gravado com domínio, o proxy do servidor falso e a
vitrine de peças.

| Atalho | Onde está | O que o separa | Responde na demonstração no ar? |
|---|---|---|---|
| `/__duplo/*`: entrar como pessoa fictícia e criar laudo pronto, no servidor falso do front | `web/vite.config.ts:19`, `web/duplo/servidor.ts:121` | O proxy só existe nos servidores de desenvolvimento e de prévia do Vite, e só quando nenhum back de verdade foi configurado. O que o Caddy serve é a montagem, sem proxy. O servidor falso escuta só em `127.0.0.1`. Nenhum código de `web/src/` chama essa rota | Não |
| `/pecas`: vitrine das peças da interface | `web/src/rotas.tsx:83` | Só entra com `import.meta.env.DEV`. A montagem de produção não leva a rota | Não |
| Servidor falso do front | `web/duplo/` | Fica fora de `web/src/`. Da pasta `web/`, a imagem do Caddy leva só o front já montado (`demo/caddy.Dockerfile:13`) | Não |
| `GET` e `PUT /_simulador/situacao`: provoca situações no simulador da leitura | `ia/simulador/servidor.py:365` | Toda rota do simulador exige o código do módulo de ingestão (`ia/simulador/servidor.py:167`), e o Caddy não encaminha nada para o simulador | Só na rede interna |
| Contrato OpenAPI da API | `backend/src/Sanduleak.Api/Program.cs:104` | Só é publicado fora de produção, e o Caddy da demonstração não encaminha `/openapi` | Não |
| Cookie de sessão sem `Secure` | `backend/src/Sanduleak.Api/Program.cs:92` | Em produção a API se recusa a subir assim | Não |
| `criar-revisor`: cria a conta de revisor do time | `backend/src/Sanduleak.Api/Program.cs:35`, `demo/compose.yaml:79` | É comando de linha, nunca rota. Na demonstração roda uma vez na subida, com contato fictício gerado na hora (`demo/gerar_env.py:38`) | Não é rota |
| Compose de desenvolvimento do back | `backend/deploy/compose.yaml` | Ambiente `Development` (linha 52) e portas presas a `127.0.0.1` (linhas 21, 38 e 71) | Não é usado |
| Sobreposição para o front de desenvolvimento | `web/ambiente/compose.front.yaml` | Só troca a origem aceita e o limite de entrada, e só quando é passada junto com o compose do back | Não é usada |
| Painel: reservar um acesso (`POST /demo/acessos`) | `demo/painel/servidor.py:221` | Limite por endereço e por hora (`demo/painel/servidor.py:86`). Só contas fictícias | Sim, de propósito |
| Painel: página do acesso e `/demo/a/<token>/codigos` | `demo/painel/servidor.py:207` | Só abre com o token do acesso, de 192 bits (`demo/painel/estoque.py:46`). Mostra só os avisos das contas fictícias daquele acesso. Sem cache e sem `Referer` (`demo/painel/servidor.py:31`). O registro omite o token (`demo/painel/servidor.py:105`) | Sim, de propósito: faz o papel do e-mail e do SMS |
| Painel: entrada sem cadastro (`/demo/entrar/...`) | `demo/painel/entrada.py`, `demo/painel/servidor.py:153` | Descrita na seção acima | Sim, de propósito |
| Painel: laudos de exemplo (`/demo/laudos/...`) | `demo/painel/servidor.py:195` | Os nomes vêm de uma lista fixa, sem caminho livre | Sim |
| Validação do documento da família desligada | `demo/compose.yaml:27` | Configuração que só o compose da demonstração faz | Sim, de propósito |
| Limite de pedidos de entrada mais folgado, de 120 por minuto | `demo/gerar_env.py:41` | Atrás do Caddy todos chegam pelo mesmo endereço. O padrão da API é 5 por minuto (`backend/src/Sanduleak.Api/Program.cs:80`) | Sim |
| Trava de fictícios | `ia/comum/ficticios.py`, `ia/modulo/comandante.py:376` | Não é atalho, é proteção: PDF fora da lista de 228 laudos fictícios é recusado, e um teste garante que nenhuma variável de ambiente desliga a trava (`ia/comum/testes/test_ficticios.py`) | Sim |

Conferido de fora em 12/12/2026: `https://demo.sanduleak.org/__duplo/entrar`, `/pecas`, `/openapi/v1.json` e
`/_simulador/situacao` devolvem a página do aplicativo, que não tem essas rotas, e
`/api/v1/_simulador/situacao` devolve 404.

## O que o projeto ainda não faz

- **Limite de pedidos por visitante.** O limite conta pelo endereço da conexão, que atrás do Caddy é o do
  proxy. Vale para todos somados, e só nas rotas de entrada. As demais rotas, incluído o envio, não têm
  limite por sessão.
- **HSTS e política de conteúdo no aplicativo.** O bloco do aplicativo em `demo/Caddyfile` ainda não manda
  `Strict-Transport-Security` nem `Content-Security-Policy` para o front. O painel tem política de conteúdo,
  e a página do projeto tem as duas.
- **E-mail e SMS de verdade.** O único remetente grava a mensagem, com o link e o código, num arquivo. Na
  demonstração, a página do acesso mostra esses códigos a quem tiver o endereço dela. Isso só é aceitável
  com contas fictícias.
- **Trava por ambiente para as peças simuladas.** O remetente que grava os avisos em arquivo
  (`backend/src/Sanduleak.Api/Program.cs:73`, `backend/src/Sanduleak.Worker/Program.cs:23`) e o carimbo de
  tempo local da conferência diária do registro (`backend/src/Sanduleak.Worker/Program.cs:44`) são ligados
  em qualquer ambiente. Antes de dado real, os dois dão lugar a serviços de verdade, e hoje o código não
  impede subir sem essa troca.
- **Conferência do tipo do arquivo na API.** A API confere o tamanho; o conteúdo é conferido pelo módulo de
  ingestão.
- **Criptografia dos dados em repouso** além do que o disco do servidor oferece.
- **Cópia de segurança e plano de recuperação** do banco e do armazenamento.
- **Imagens fixadas por resumo** (`sha256`) e arquivo de trava das dependências do back. As versões estão
  fixadas, os resumos não.
- **Integração contínua, análise automática de dependências e de código.**
- **Verificação de saúde** de cada serviço e alerta quando um deles para.
- **Credencial do armazenamento com menos poder.** A API usa a única identidade do armazenamento, que tem
  ação de administração.
- **Sessão mais curta.** Trinta dias é muito para dado de saúde e será revisto antes de qualquer dado real.
- **Teste de invasão e auditoria externa.**
- **As obrigações legais** para tratar dado de saúde de criança (base legal, consentimento do responsável,
  relatório de impacto, encarregado, contratos) ainda não foram cumpridas. Enquanto não forem, nenhum
  documento real entra no sistema.
