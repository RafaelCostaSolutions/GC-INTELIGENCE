# GC Intelligence — arquitetura do backend

## Decisões

- Monólito modular FastAPI, PostgreSQL 16, SQLAlchemy 2 e Alembic.
- `hospitals` permanece como tabela-raiz de instituições por compatibilidade. `institution_type` diferencia hospital, clínica, laboratório diagnóstico e laboratório veterinário.
- `hospital_id` é a chave canônica de tenant em todas as tabelas de dados institucionais. Não há `clinic_id` separado: clínica é um tipo de instituição e usa o mesmo identificador.
- RLS em PostgreSQL é a última barreira de isolamento. A role de runtime `gc_app` é separada da role de migração, não é superuser e não tem `BYPASSRLS`; readiness valida essa condição.
- A resolução de login/refresh/reset usa uma policy de leitura temporária; as escritas continuam condicionadas ao tenant. Contextos são limpos no fim da requisição.
- Logs estruturados incluem request ID, método, rota, status e duração, sem corpos, tokens ou dados clínicos.
- Métricas Prometheus têm rótulos de baixa cardinalidade (método, rota e status); endpoint é desabilitado por padrão e exige bearer token quando ativado.
- Health checks separam liveness de readiness; readiness verifica PostgreSQL e Redis.
- Upload suporta disco local e S3-compatible, com chaves aleatórias, prefixo institucional, validação de magic bytes, limite de tamanho e SHA-256.
- A assinatura HMAC-SHA256 identifica o signatário e protege a integridade, mas não é assinatura ICP-Brasil nem assinatura qualificada. Para validade jurídica específica, será necessário fluxo de certificado X.509/ICP-Brasil e revisão regulatória.

## Configuração operacional

Variáveis: `APP_ENV`, `DATABASE_URL` (role de runtime), `MIGRATION_DATABASE_URL` (role de migração), `SECRET_KEY`, `SIGNING_KEY`, `REDIS_URL`, `S3_ENABLED`, `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `METRICS_ENABLED` e `METRICS_TOKEN`.

Em produção, cadastro público e modo de debug devem estar desativados; `SECRET_KEY` e `SIGNING_KEY` são segredos distintos com pelo menos 32 caracteres. Credenciais S3 devem vir da role/credential chain do ambiente, não de valores versionados no repositório.

## Operação

- `GET /api/v1/health/live`: processo ativo.
- `GET /api/v1/health/ready`: PostgreSQL e Redis disponíveis.
- `GET /metrics`: métricas Prometheus, apenas quando explicitamente ativado e protegido por token.
- Executar migrations em serviço/runner separado com credencial de migração; não injetar esse segredo no container da API. O Docker Compose local cria a role `gc_app` e concede DML/default privileges; em produção, provisionar role e privilégios equivalentes com senha/secret gerenciado.
- Validar RLS em PostgreSQL com role sem superuser/BYPASSRLS e testes negativos entre duas instituições.
