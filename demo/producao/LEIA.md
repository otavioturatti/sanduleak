# A página do projeto no ar

A página de `sanduleak.org` é servida pela mesma máquina da demonstração, pelo mesmo Caddy.

- `pagina.caddy`: o endereço `sanduleak.org`, com compressão, cache e cabeçalhos de segurança. O `Caddyfile` da demonstração importa todo `*.caddy` da pasta de extras (`EXTRAS_CADDY` no `.env`), montada em `/etc/caddy/extra`.
- `pos_montagem.py`: gera, a partir das páginas de `site/`, o `robots.txt`, o `sitemap.xml`, o `llms.txt`, o Markdown de cada página, os dados estruturados e as páginas "Como testar". O roteiro de teste fica em `como-testar/`, em três línguas.
- `publicar-pagina.sh`: envia `site/` e o `pagina.caddy` para a pasta de extras, pede ao Caddy que valide a configuração e só então recarrega. Se a validação falhar, volta o que estava no ar.

## Publicar

```
python -X utf8 demo/producao/pos_montagem.py site --sem-fontes
SANDULEAK_PROJETO=<projeto de nuvem> bash demo/producao/publicar-pagina.sh
```

Quando a rede de quem publica barra a saída pela porta 22, use `SANDULEAK_TUNEL=1`: a entrada passa pelo túnel do Google (IAP), liberado por uma regra de firewall só para a faixa desse serviço; quem entra é decidido pelo IAM do projeto.

## Ver localmente

```
python -m http.server 8080 --directory site
```
