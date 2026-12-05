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
6. Inicie a API: `uvicorn app.main:app --reload`.
7. Inicie o worker persistente de webhooks em outro processo/container: `python -m app.modules.outbox_worker`.

O worker deve permanecer ativo em produção, usar a mesma configuração de banco da API e executar com a role de runtime não privilegiada. Ele consulta a outbox por instituição, reivindica eventos com lock `SKIP LOCKED`, usa lease de 10 minutos para recuperar trabalhos interrompidos e aplica backoff exponencial com limite de oito tentativas. Pode haver reentrega em caso de falha de processo após o destino receber o webhook; os consumidores devem tratar `X-GC-Event-Id` como chave de idempotência.

## Multi-tenancy

A tabela `hospitals` cadastra instituições; `institution_type` diferencia hospital, clínica, laboratório diagnóstico e laboratório veterinário. `hospital_id` é a chave canônica de tenant em todas as tabelas institucionais. RLS PostgreSQL protege usuários, pacientes, profissionais, laudos e tokens. A API usa a role não privilegiada `gc_app`; Alembic usa `MIGRATION_DATABASE_URL` com credencial de migração. Readiness falha se a role de runtime for superuser ou `BYPASSRLS`. O tenant vem da identidade autenticada, nunca de um valor arbitrário enviado pelo cliente.

## Observabilidade

Logs JSON e `X-Request-ID`; métricas Prometheus com `METRICS_ENABLED=true` e `METRICS_TOKEN`; health checks de liveness e readiness para PostgreSQL/Redis.

## Upload e assinatura

Upload valida o conteúdo real (PDF/PNG/JPEG/texto), tamanho e hash. Storage local é padrão; S3-compatible pode ser ativado com `S3_ENABLED=true` e bucket configurado. Assinatura HMAC-SHA256 é uma assinatura técnica de integridade/atribuição, não ICP-Brasil.

## Testes

`pytest -v`, `ruff check app tests migrations`, `mypy app`. Testes de RLS devem usar PostgreSQL com role não privilegiada. Nunca use dados reais de pacientes antes da revisão de segurança, privacidade, backups e requisitos regulatórios.

## GC-03/04/11/12/13/14 — módulos de gestão

- Auth: access JWT curto, refresh token rotativo/revogável, reset token de uso único e limite de tentativas de login por IP/e-mail via Redis. O contador e o TTL são atualizados atomicamente por Lua. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` e `FRONTEND_BASE_URL` para entrega real de recuperação de senha. `AUTH_DEBUG` só deve permanecer ativo em desenvolvimento.
- RBAC: perfis institucionais existentes com permissões padrão e overrides por instituição; administração de usuários e permissões restrita ao perfil `admin`.
- Financeiro: lançamentos de receita/despesa, status, vencimento, filtros e resumo de valores efetivamente pagos. O resumo diferencia o período consultado do mês corrente; indicadores mensais usam `paid_at`. A transição de `paid` para outro status limpa `paid_at`. Não substitui contabilidade/faturamento fiscal.
- Auditoria: eventos tenant-scoped, captura de alterações ORM sem copiar valores clínicos e trilha append-only no PostgreSQL.
- Relatórios: jobs de relatórios de auditoria/financeiro com exportação CSV, XLSX e PDF sob demanda.
- Integrações: webhooks HTTPS assinados com HMAC-SHA256, segredo criptografado com `SECRET_KEY`, outbox persistente e worker dedicado. O dispatcher resolve DNS uma vez, valida todos os IPs retornados e conecta diretamente ao IP público validado, mantendo SNI/validação TLS pelo hostname; redirects são desabilitados. Configure destinos públicos HTTPS. Integrações FHIR/HL7/WhatsApp exigem credenciais, endpoints e contratos do provedor antes de serem habilitadas.

Após atualizar o código, aplique migrations: `docker compose --profile tools run --rm migrate`. Os módulos novos são protegidos por RLS e usam `hospital_id` como escopo canônico.
