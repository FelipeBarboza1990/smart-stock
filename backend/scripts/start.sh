#!/usr/bin/env sh
# Inicialização em produção: aplica as migrações e sobe o servidor.
# --proxy-headers faz o rate limit enxergar o IP real do cliente atrás do proxy do Render/Docker.
set -e
alembic upgrade head
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips="*"
