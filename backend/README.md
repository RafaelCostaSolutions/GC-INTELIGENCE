# GC Intelligence — Backend

API REST FastAPI em monólito modular. Python em `backend/`; frontend React/TypeScript em `/src`.

## Stack

Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, PostgreSQL 16, Alembic, PyJWT, Argon2id, Redis 7, boto3, Prometheus Client, pytest, Ruff e mypy.

## Execução local

1. Copie `.env.example` para `.env`.
2. Configure `SECRET_KEY` e `SIGNING_KEY` diferentes.
3. Inicie dependências: `docker compose up -d db redis` (em volume novo, o Postgres cria a role de runtime `gc_app`, sem `BYPASSRLS`). Se já existir um volume `pgdata` anterior, aplique a criação/atualização da role com `docker compose exec -T db psql -U postgres -d gc_intelligence -f /docker-entrypoint-initdb.d/01-roles.sql`.
4. Instale `pip install -r requirements.txt`.
5. Aplique o schema com `docker compose --profile tools run --rm migrate`. Esse serviço usa a credencial de migração; o container da API não recebe essa credencial.
6. Inicie `uvicorn app.main:app --reload`.

## Multi-tenancy

A tabela `hospitals` cadastra instituições; `institution_type` diferencia hospital, clínica, laboratório diagnóstico e laboratório veterinário. `hospital_id` é a chave canônica de tenant em todas as tabelas institucionais. RLS PostgreSQL protege usuários, pacientes, profissionais, laudos e tokens. A API usa a role não privilegiada `gc_app`; Alembic usa `MIGRATION_DATABASE_URL` com credencial de migração. Readiness falha se a role de runtime for superuser ou `BYPASSRLS`. O tenant vem da identidade autenticada, nunca de um valor arbitrário enviado pelo cliente.

## Observabilidade

Logs JSON e `X-Request-ID`; métricas Prometheus com `METRICS_ENABLED=true` e `METRICS_TOKEN`; health checks de liveness e readiness para PostgreSQL/Redis.

## Upload e assinatura

Upload valida o conteúdo real (PDF/PNG/JPEG/texto), tamanho e hash. Storage local é padrão; S3-compatible pode ser ativado com `S3_ENABLED=true` e bucket configurado. Assinatura HMAC-SHA256 é uma assinatura técnica de integridade/atribuição, não ICP-Brasil.

## Testes

`pytest -v`, `ruff check app tests migrations`, `mypy app`. Testes de RLS devem usar PostgreSQL com role não privilegiada. Nunca use dados reais de pacientes antes da revisão de segurança, privacidade, backups e requisitos regulatórios.
