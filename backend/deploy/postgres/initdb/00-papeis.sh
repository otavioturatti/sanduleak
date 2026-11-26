#!/bin/sh
# Primeira subida do contêiner: cria os papéis com as senhas do ambiente.
set -eu
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v banco="$POSTGRES_DB" \
  -v senha_owner="$SENHA_OWNER" -v senha_app="$SENHA_APP" -v senha_worker="$SENHA_WORKER" \
  -v senha_review="$SENHA_REVIEW" -v senha_audit="$SENHA_AUDIT" \
  -f /sanduleak-sql/01-papeis.sql
