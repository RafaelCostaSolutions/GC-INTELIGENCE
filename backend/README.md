# GC Intelligence — Backend

API REST do GC Intelligence, construída com FastAPI e organizada como monólito modular. O código Python fica exclusivamente em `backend/`; o frontend React/TypeScript continua em `/src`.

## Stack

Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, PostgreSQL 16, psycopg 3, Alembic, PyJWT, Argon2id, Redis 7, pytest, Ruff e mypy.

## Executar localmente

1. Copie `.env.example` para `.env`.
2. Ajuste `SECRET_KEY` para um segredo aleatório com pelo menos 32 caracteres.
3. Inicie PostgreSQL e Redis: `docker compose up -d db redis`.
4. Crie ambiente virtual Python 3.12 e instale dependências:

   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

5. Aplique migrations: `alembic upgrade head`.
6. Inicie a API: `uvicorn app.main:app --reload`.
7. Documentação interativa: `http://localhost:8000/docs`; prefixo REST: `/api/v1`.

Para iniciar também a API em container: `docker compose up --build`.

## Funcionalidades já consolidadas

O código anteriormente desenvolvido nas branches de GC-2 a GC-6 foi incorporado em `app/legacy/` como camada transitória de compatibilidade, com rotas integradas ao router `/api/v1`. Inclui:

- instituições/hospitais, usuários, pacientes e profissionais;
- login, JWT, refresh token rotativo, logout e recuperação de senha;
- RBAC com os papéis admin, gestor, médico, enfermeiro, recepcionista e técnico de laboratório;
- escopo institucional derivado do usuário autenticado;
- migrations iniciais e policies PostgreSQL RLS;
- erros padronizados, request ID e logs JSON de requisição;
- upload local de laudos, hash SHA-256 e assinatura/verificação HMAC.

Consulte [docs/database.md](docs/database.md) para o modelo atual e [../docs/backend-architecture.md](../docs/backend-architecture.md) para decisões e limitações.

## Testes e qualidade

Executar a partir desta pasta:

- `pytest -v`
- `ruff check app tests migrations`
- `mypy app`

Os testes da API usam banco SQLite isolado e temporário. Para validar RLS de verdade, configure `GC_RLS_TEST_DATABASE_URL` apontando para um banco PostgreSQL descartável. O teste cria uma role não privilegiada para verificar isolamento.

## Segurança e limitações conhecidas

- `AUTH_ALLOW_PUBLIC_REGISTRATION=true` e `AUTH_DEBUG=true` são somente para desenvolvimento/testes. Em produção, desabilite ambos e implemente provisionamento por convite/admin.
- A tabela `hospitals` é a entidade institucional da versão atual; a generalização formal para clínicas/laboratórios e renomeação para `organizations` exige migration.
- O resumo financeiro atual contém valores demonstrativos.
- A assinatura HMAC é uma verificação técnica de integridade/atribuição, não assinatura qualificada ICP-Brasil.
- Upload usa disco local; S3 ainda não está integrado.
- Recuperação de senha gera token, mas o envio de e-mail ainda não está conectado.
- O frontend ainda usa o contrato legado `POST /actions`; a adaptação para a API REST deve ocorrer em trabalho próprio.

Não usar dados reais de pacientes antes de concluir a revisão de segurança, privacidade, infraestrutura, backups e requisitos regulatórios.
