# GC Intelligence — Backend

API REST FastAPI em monólito modular. Python em `backend/`; frontend React/TypeScript em `/src`.

## Documentação do projeto

Consulte [docs/project-overview.md](docs/project-overview.md) para a visão consolidada do projeto, arquitetura, decisões técnicas, módulos implementados, estado das PRs, validação, limitações e próximos passos. Os documentos especializados estão listados ao final desse documento.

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

A tabela `hospitals` cadastra instituições; `institution_type` diferencia hospital, clínica, laboratório diagnóstico e laboratório veterinário. `hospital_id` é a chave canônica de tenant em todas as tabelas institucionais. RLS PostgreSQL protege usuários, pacientes, profissionais, laudos, tokens, financeiro, auditoria, relatórios, integrações, equipamentos, manutenções, alertas, agenda, prontuário, prescrições, alergias, solicitações de exames e preferências de comunicação. A API usa a role não privilegiada `gc_app`; Alembic usa `MIGRATION_DATABASE_URL` com credencial de migração. Readiness falha se a role de runtime for superuser ou `BYPASSRLS`. O tenant vem da identidade autenticada, nunca de um valor arbitrário enviado pelo cliente.

## Observabilidade (BE-06)

Logs JSON estruturados, correlação por `X-Request-ID`, métricas HTTP Prometheus e health checks de liveness/readiness para PostgreSQL/Redis. Ative `METRICS_ENABLED=true` e configure `METRICS_TOKEN` (mínimo de 32 caracteres em produção) para expor `/metrics`. Respostas de erro seguem `{code, message}`; detalhes internos e payloads clínicos não são devolvidos ao cliente.

## Upload e assinatura (BE-07)

Upload valida o conteúdo real (PDF/PNG/JPEG/texto), tamanho e hash SHA-256. Storage local é padrão; S3-compatible pode ser ativado com `S3_ENABLED=true` e bucket configurado. Assinatura HMAC-SHA256 é uma assinatura técnica de integridade/atribuição, não uma assinatura ICP-Brasil ou certificado qualificado. O uso em produção deve ser validado juridicamente e integrado ao fluxo de identidade/autorização institucional.

## APIs operacionais

- **GC-05 Equipamentos:** `GET/POST /api/v1/equipment`, `GET/PATCH /api/v1/equipment/{id}`; patrimônio único por instituição, categoria, fabricante/modelo, localização, criticidade, situação e desativação lógica.
- **GC-08 Manutenção:** `GET/POST /api/v1/maintenance`, `PATCH /api/v1/maintenance/{id}`; agenda preventiva/corretiva, status, fornecedor, custo e conclusão. O agendamento atual é por ocorrência; recorrência automática e ordens de serviço avançadas ficam para etapa posterior.
- **GC-09 Alertas:** `GET/POST /api/v1/alerts`, `POST /api/v1/alerts/{id}/acknowledge` e `/resolve`; severidade, origem e ciclo de vida. A API registra e gerencia alertas, mas regras automáticas, notificações WhatsApp/e-mail e escalonamento ainda dependem de integrações e critérios operacionais.
- **GC-10 Indicadores:** `GET /api/v1/indicators/summary`; consolida equipamentos, manutenções vencidas, alertas abertos/críticos e financeiro pago, sempre no escopo da instituição. São indicadores descritivos, não previsões de IA.
- As rotas operacionais exigem perfil `admin` ou `gestor` e aplicam isolamento por tenant/RLS.

## Outros módulos (GC-03/04/11/12/13/14)

- Auth: access JWT curto, refresh token rotativo/revogável, reset token de uso único e limite de tentativas de login por IP/e-mail via Redis. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` e `FRONTEND_BASE_URL` para entrega real de recuperação de senha. `AUTH_DEBUG` só deve permanecer ativo em desenvolvimento.
- RBAC: perfis institucionais existentes com permissões padrão e overrides por instituição; administração de usuários e permissões restrita ao perfil `admin`.
- Financeiro: lançamentos de receita/despesa, status, vencimento, filtros e resumo de valores efetivamente pagos. Não substitui contabilidade/faturamento fiscal.
- Auditoria: eventos tenant-scoped, captura de alterações ORM sem copiar valores clínicos e trilha append-only no PostgreSQL.
- Relatórios: exportação CSV, XLSX e PDF sob demanda.
- Integrações: webhooks HTTPS assinados com HMAC-SHA256, segredo criptografado com `SECRET_KEY`, outbox e entrega em background. Integrações FHIR/HL7/WhatsApp exigem credenciais, endpoints e contratos do provedor antes de serem habilitadas.

## Testes e migrações

Execute `pytest -v`, `ruff check app tests migrations` e `mypy app`. Testes de RLS devem usar PostgreSQL com role não privilegiada. As migrations novas são `0009_equipment_maintenance_alerts` e `0010_clinical_workflows`; após atualizar o código, aplique `docker compose --profile tools run --rm migrate`. Nunca use dados reais de pacientes antes da revisão de segurança, privacidade, backups e requisitos regulatórios.

## Fluxos clínicos (BE-10 a BE-15 / GC-20 a GC-26)

Consulte [docs/clinical-workflows.md](docs/clinical-workflows.md) para contratos de pacientes, profissionais, especialidades, agenda, check-in, prontuário, prescrição, alertas de alergia/interação, solicitações de exames e WhatsApp. A busca de pacientes aceita `q` ou `cpf`; a busca global está em `GET /api/v1/search`.

Para WhatsApp, configure `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` e `WHATSAPP_API_VERSION`. O paciente precisa ter autorização de comunicação registrada. A API envia apenas aviso genérico com link do portal; o frontend precisa disponibilizar o acesso autenticado aos documentos. A API não transmite o conteúdo clínico diretamente na mensagem.

**Limites regulatórios e clínicos:** a numeração de receitas especiais é identificador interno e não substitui talonário/numeração oficial; HMAC-SHA256 não é assinatura ICP-Brasil. As regras de interação medicamentosa são cadastradas e revisadas pela instituição e não constituem base farmacológica completa. Não utilizar os alertas como decisão clínica autônoma.


## Confiabilidade e hardening (BE-80 a BE-83)

Consulte [docs/be80-be83-platform-hardening.md](docs/be80-be83-platform-hardening.md) para os procedimentos de carga, backup/restauração, segurança de borda e preflight de migração legada.

- Carga: `performance/k6_search_load.js` (perfil de referência de 500 VUs).
- Backup cifrado: `scripts/backup_postgres.sh` (pg_dump + age + SHA-256).
- Restauração isolada: `scripts/restore_verify_postgres.sh`.
- Pré-validação CSV não destrutiva: `scripts/validate_legacy_csv.py`.
- Rate limiting Redis e headers de segurança: `app/core/platform_security.py`.

Esses recursos exigem configuração operacional. Não afirmam que carga, restauração, WAF, TLS, KMS ou migração de dados reais já foram homologados.


## Inteligência e relatórios (BE-61 a BE-67)

Consulte [docs/be61-be67-intelligence-reporting.md](docs/be61-be67-intelligence-reporting.md) para contratos, fórmula do indicador de eficiência, limitações dos baselines e endpoints de IA/relatórios.


## Jornada laboratorial e LGPD (BE-68 a BE-70)

Consulte [docs/be68-be70-patient-journey-lgpd.md](docs/be68-be70-patient-journey-lgpd.md) para a jornada de comunicação, integração dos impactos de manutenção e governança de dados pessoais.
Migration: `0017_privacy_messaging`. Configure finalidade e base legal, consentimentos, telefone e credenciais do WhatsApp antes de habilitar mensagens. A comunicação usa conteúdo genérico; resultados e dados clínicos permanecem no portal autenticado.
