# Sites a mais do Caddy

O Caddy da demo lê os arquivos `*.caddy` desta pasta, se houver algum (`import /etc/caddy/extra/*.caddy`
no `Caddyfile`). Sem nenhum, só a demo é servida. A pasta vem vazia de propósito.

O site que a mesma máquina serve junto com a demo é a página do projeto, `sanduleak.org`. O bloco do Caddy
dela está em `../producao/pagina.caddy`, os arquivos da página estão em `../../site/`, e o passo a passo para
pôr no ar está em `../producao/LEIA.md`.

Em resumo: copie o `pagina.caddy` e a pasta `site/` para uma pasta de fora do repositório e aponte
`EXTRAS_CADDY` no `.env` para ela. A pasta entra no contêiner em `/etc/caddy/extra`, só para leitura.
