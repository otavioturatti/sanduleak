# Caddy com o front do Arthur já montado. Sem a pasta web/, serve a página provisória da demo.
FROM node:24-alpine AS web
WORKDIR /src
COPY . .
RUN if [ -f web/package.json ]; then \
      cd web && npm ci && npm run build && cp -r dist /saida; \
    else \
      cp -r demo/web-provisorio /saida; \
    fi

FROM caddy:2.10-alpine
COPY demo/Caddyfile /etc/caddy/Caddyfile
COPY --from=web /saida /srv
