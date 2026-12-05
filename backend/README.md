# GC Intelligence — Backend

API REST FastAPI em monólito modular. Python em `backend/`; frontend React/TypeScript em `/src`.

## Documentação do projeto

Consulte [docs/project-overview.md](docs/project-overview.md) para a visão consolidada do projeto, arquitetura, decisões técnicas, módulos implementados, estado das PRs, validação, limitações e próximos passos. Os documentos especializados estão listados ao final desse documento.

## Stack

Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, PostgreSQL 16, Alembic, PyJWT, Argon2id, Redis 7, boto3, Prometheus Client, pytest, Ruff e mypy.

## Execução local e implantação com Docker Compose

1. Copie `.env.example` para `.env`.
2. Configure `SECRET_KEY` e `SIGNING_KEY` diferentes e fortes. Em produção, substitua também as credenciais de desenvolvimento do PostgreSQL por segredos provisionados no ambiente.
3. Inicie dependências: `docker compose up -d db redis` (em volume novo, o Postgres cria a role de runtime `gc_app`, sem `BYPASSRLS`). Se já existir um volume `pgdata` anterior, aplique a criação/atualização da role com `docker compose exec -T db psql -U postgres -d gc_intelligence -f /docker-entrypoint-initdb.d/01-roles.sql`.
4. Instale `pip install -r requirements.txt` se for executar a API fora do Docker.
5. Aplique o schema com `docker compose --profile tools run --rm migrate`. Esse serviço usa a credencial de migração; os containers da API e do worker não recebem essa credencial.
6. Inicie API e worker continuamente: `docker compose up -d --build api outbox-worker`.

O serviço `outbox-worker` usa a mesma imagem e configuração de banco/Redis da API, executa `python -m app.modules.outbox_worker`, aguarda PostgreSQL e Redis ficarem saudáveis e reinicia automaticamente em caso de encerramento ou falha (`restart: unless-stopped`). Para acompanhar: `docker compose logs -f outbox-worker`. Para verificar o estado: `docker compose ps outbox-worker`. Não execute migrations pelo worker.

O worker consulta a outbox por instituição em rodízio, reivindica um evento por vez imediatamente antes do envio com lock `SKIP LOCKED`, usa lease de 10 minutos para recuperar trabalhos interrompidos e aplica backoff exponencial com limite de oito tentativas. Isso evita que o lease de eventos aguardando na fila expire enquanto outros eventos do mesmo lote estão sendo enviados. Pode haver reentrega em caso de falha de processo após o destino receber o webhook; os consumidores devem tratar `X-GC-Event-Id` como chave de idempotência. Em produção, mantenha pelo menos uma instância do worker ativa e monitore reinícios e logs.

## Multi-tenancy

A tabela `hospitals` cadastra instituições; `institution_type` diferencia hospital, clínica, laboratório diagnóstico e laboratório veterinário. `hospital_id` é a chave canônica de tenant em todas as tabelas institucionais. RLS PostgreSQL protege usuários, pacientes, profissionais, laudos, tokens e as novas tabelas operacionais de equipamentos, manutenções e alertas. A API e o worker usam a role não privilegiada `gc_app`; Alembic usa `MIGRATION_DATABASE_URL` com credencial de migração. Readiness falha se a role de runtime for superuser ou `BYPASSRLS`. O tenant vem da identidade autenticada, nunca de um valor arbitrário enviado pelo cliente.

## Observabilidade

Logs JSON e `X-Request-ID`; métricas Prometheus com `METRICS_ENABLED=true` e `METRICS_TOKEN`; health checks de liveness e readiness para PostgreSQL/Redis.

## Upload e assinatura

Upload valida o conteúdo real (PDF/PNG/JPEG/texto), tamanho e hash. Storage local é padrão; S3-compatible pode ser ativado com `S3_ENABLED=true` e bucket configurado. Assinatura HMAC-SHA256 é uma assinatura técnica de integridade/atribuição, não ICP-Brasil.

## APIs operacionais

- **GC-05 Equipamentos:** `GET/POST /api/v1/equipment`, `GET/PATCH /api/v1/equipment/{id}`; patrimônio único por instituição, categoria, fabricante/modelo, localização, criticidade, situação e desativação lógica.
- **GC-08 Manutenção:** `GET/POST /api/v1/maintenance`, `PATCH /api/v1/maintenance/{id}`; agenda preventiva/corretiva, status, fornecedor, custo e conclusão. O agendamento atual é por ocorrência; recorrência automática e ordens de serviço avançadas ficam para etapa posterior.
- **GC-09 Alertas:** `GET/POST /api/v1/alerts`, `POST /api/v1/alerts/{id}/acknowledge` e `/resolve`; severidade, origem e ciclo de vida. A API registra e gerencia alertas, mas regras automáticas, notificações WhatsApp/e-mail e escalonamento ainda dependem de integrações e critérios operacionais.
- **GC-10 Indicadores:** `GET /api/v1/indicators/summary`; consolida equipamentos, manutenções vencidas, alertas abertos/críticos e financeiro pago, sempre no escopo da instituição. São indicadores descritivos, não previsões de IA.
- As rotas operacionais exigem perfil `admin` ou `gestor` e aplicam isolamento por tenant/RLS.

## Testes

`pytest -v`, `ruff check app tests migrations`, `mypy app`. Testes de RLS devem usar PostgreSQL com role não privilegiada. Nunca use dados reais de pacientes antes da revisão de segurança, privacidade, backups e requisitos regulatórios.

## GC-03/04/11/12/13/14 — módulos de gestão

- Auth: access JWT curto retornado no JSON; refresh token rotativo/revogável entregue exclusivamente em cookie `gc_refresh_token` `HttpOnly`, `SameSite=Lax`, com caminho derivado de `API_V1_PREFIX` (e `Secure` em staging/produção). Os endpoints de refresh/logout leem o cookie; o refresh token não é exposto ao JavaScript nem ao corpo JSON. O frontend deve enviar requests com credenciais (`credentials: include`/`withCredentials: true`) e manter o access token apenas em memória. O cookie `SameSite=Lax` pressupõe frontend e API no mesmo site; domínios cross-site exigem desenho CSRF específico. Reset token de uso único e limite de tentativas de login por IP/e-mail via Redis. O contador e o TTL são atualizados atomicamente por Lua. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` e `FRONTEND_BASE_URL` para entrega real de recuperação de senha. `AUTH_DEBUG` só deve permanecer ativo em desenvolvimento.
- RBAC: perfis institucionais existentes com permissões padrão e overrides por instituição; administração de usuários e permissões restrita ao perfil `admin`.
- Financeiro: lançamentos de receita/despesa, status, vencimento, filtros e resumo de valores efetivamente pagos. O resumo diferencia o período consultado do mês corrente; indicadores mensais usam `paid_at`. A transição de `paid` para outro status limpa `paid_at`. Não substitui contabilidade/faturamento fiscal.
- Auditoria: eventos tenant-scoped, captura de alterações ORM sem copiar valores clínicos e trilha append-only no PostgreSQL.
- Relatórios: jobs persistidos de auditoria/financeiro com exportação CSV, XLSX e PDF. O POST registra a solicitação; a geração é síncrona no primeiro GET `/reports/{id}/download`. Ainda não há worker dedicado para geração assíncrona de relatórios.
- Integrações: webhooks HTTPS assinados com HMAC-SHA256, segredo criptografado com `SECRET_KEY`, outbox persistente e worker dedicado. O dispatcher resolve DNS uma vez, valida todos os IPs retornados e conecta diretamente ao IP público validado, mantendo SNI/validação TLS pelo hostname; redirects são desabilitados. Configure destinos públicos HTTPS. Integrações FHIR/HL7/WhatsApp exigem credenciais, endpoints e contratos do provedor antes de serem habilitadas.

Após atualizar o código, aplique migrations: `docker compose --profile tools run --rm migrate`. Os módulos novos são protegidos por RLS e usam `hospital_id` como escopo canônico.
