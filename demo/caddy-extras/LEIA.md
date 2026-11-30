# Sites a mais do Caddy

O Caddy da demo lê os arquivos `*.caddy` desta pasta, se houver algum (`import /etc/caddy/extra/*.caddy`
no `Caddyfile`). Sem nenhum, só a demo é servida.

Numa máquina que sirva outro site junto com a demo, aponte `EXTRAS_CADDY` no `.env` para uma pasta de
fora do repositório, com o arquivo `.caddy` e os arquivos do site. A pasta entra no contêiner em
`/etc/caddy/extra`, só para leitura.
