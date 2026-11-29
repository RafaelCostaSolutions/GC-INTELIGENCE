# GC Intelligence — Backend

Backend da plataforma GC Intelligence. A API é um **monólito modular**: um deploy, domínios separados e contratos internos claros. O frontend React/TypeScript permanece na raiz atual; todo o código Python fica em `backend/`.

## Stack oficial

- Python 3.12
- FastAPI + Pydantic v2
- PostgreSQL 16
- SQLAlchemy 2 + psycopg 3 (sessões síncronas nesta fase)
- Alembic para migrations
- Redis 7 para cache e, quando houver caso real, broker de tarefas
- S3-compatible para arquivos e laudos
- pytest, HTTPX, Ruff e mypy
- Docker e Docker Compose

## Estrutura

```text
backend/
├── app/
│   ├── api/v1/          # Rotas e contratos HTTP versionados
│   ├── core/            # Configuração e preocupações transversais
│   ├── db/              # Engine, sessões, ORM e contexto de tenant
│   ├── modules/         # Domínios de negócio
│   └── main.py          # Composição da aplicação
├── migrations/          # Histórico Alembic
├── tests/
├── .env.example
├── Dockerfile
├── docker-compose.yml
├── alembic.ini
├── pyproject.toml
└── requirements.txt
```

Cada domínio deve manter suas rotas, schemas, modelos, serviços e repositórios quando necessários. Não criar camadas vazias apenas por convenção nem importar detalhes internos de outro módulo.

## Execução local

1. Copie `.env.example` para `.env` e substitua o segredo de desenvolvimento.
2. Inicie as dependências: `docker compose up -d db`.
3. Crie e ative um ambiente virtual Python 3.12.
4. Instale: `pip install -r requirements.txt`.
5. Inicie: `uvicorn app.main:app --reload`.
6. Acesse `http://localhost:8000/docs`.

No PowerShell, ative o ambiente com `.venv\Scripts\Activate.ps1`.

## Migrations

- Criar: `alembic revision --autogenerate -m "descricao"`
- Revisar manualmente o SQL gerado.
- Aplicar: `alembic upgrade head`
- Reverter uma revisão: `alembic downgrade -1`

Nunca editar migrations já aplicadas em ambientes compartilhados. Criar migration corretiva.

## Testes e qualidade

- `pytest -v`
- `pytest --cov=app --cov-report=term-missing`
- `ruff check .`
- `ruff format .`
- `mypy app`

Testes de integração devem usar PostgreSQL real, especialmente para RLS, constraints e tipos específicos. SQLite não é substituto para testes de segurança do PostgreSQL.

## Segurança e multi-tenancy

- A identidade autenticada determina a quais instituições o usuário pertence.
- RBAC verifica papel/permissão; tenant scope verifica a instituição ativa.
- Nunca confiar em `tenant_id` enviado livremente pelo cliente.
- RLS é defesa em profundidade; políticas devem ler `current_setting('app.current_tenant_id', true)`.
- Definir o contexto usando `set_config(..., true)` na mesma transação das consultas.
- O usuário de banco da aplicação não pode ser superuser nem possuir `BYPASSRLS`.
- Senhas devem usar Argon2id; refresh tokens devem ser armazenados como hash e rotacionados.
- Não registrar tokens, senhas, payloads clínicos ou dados pessoais em logs.

## Escopo já implementado nesta fundação

Configuração centralizada, engine/sessão SQLAlchemy, contexto transacional de tenant para futura aplicação de RLS, router versionado, health checks e configuração Alembic.

**Ainda não estão implementados:** autenticação, RBAC, tabelas clínicas, políticas RLS por tabela, auditoria de negócio, filas/workers ou integração S3. Cada recurso deverá entrar com migrations, testes e critérios de aceite próprios.
