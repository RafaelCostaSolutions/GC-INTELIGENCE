# Arquitetura de deploy e CI/CD — GC Intelligence

## Componentes

| Componente | Tecnologia | Estado |
|---|---|---|
| Frontend | React 18, TypeScript, Vite | Build e typecheck no CI; cliente REST autenticado |
| Backend | FastAPI, Python 3.12 | API REST em `/api/v1`; pytest, Ruff e mypy no CI |
| Banco | PostgreSQL 16, SQLAlchemy, Alembic | Migrations executadas no CI; RLS por instituição |
| Cache | Redis 7 | Serviço provisionado no CI; uso em produção depende da configuração |
| Testes de navegador | Playwright + Chromium | Login mockado e smoke tests de navegação |

## Ambientes e variáveis

### Frontend
- `VITE_API_URL`: URL base da API, incluindo prefixo, por exemplo `https://api.exemplo.com/api/v1`.
- Desenvolvimento local: `VITE_API_PROXY` define o destino do proxy Vite; padrão `http://127.0.0.1:8000`.
- Variáveis `VITE_*` são incorporadas ao bundle e nunca podem conter segredos.

### Backend
- `APP_ENV`, `DATABASE_URL`, `SECRET_KEY`, `CORS_ORIGINS`/configuração equivalente e demais variáveis são configuradas no ambiente de execução.
- CORS deve permitir apenas as origens reais de desenvolvimento, homologação e produção.
- O backend deriva tenant do JWT; não confiar em `X-Hospital-Id` enviado pelo navegador.

Não há evidência de ambiente de homologação/produção validado nesta entrega. CI verde não equivale a deploy.

## Pipeline de CI

Arquivo: `.github/workflows/ci.yml`.

Em PRs para `main` e pushes em `main`:
1. Detecta mudanças do frontend e executa instalação, TypeScript e build Vite.
2. Executa Playwright/Chromium com login simulado para validar home, busca e navegação nos principais caminhos de Clínica e Laboratório.
3. Executa PostgreSQL 16 e Redis 7, aplica `alembic upgrade head`, Ruff, mypy e pytest.
4. A suíte backend inclui testes de autenticação, isolamento multi-tenant, RBAC e novos recursos consumidos pelo frontend.

Os testes E2E de login usam um servidor de autenticação mockado e validam o comportamento da interface. A integração real de API é coberta pela suíte backend; ainda é necessário adicionar teste E2E contra ambiente integrado com credenciais de teste isoladas antes da liberação de produção.

## Deploy

O workflow de deploy Vercel exige `VERCEL_TOKEN`, `VERCEL_ORG_ID` e `VERCEL_PROJECT_ID`. Sem os três secrets, o job encerra como ignorado, sem falhar. Isso não comprova deploy.

## Pré-requisitos para produção

- [ ] Provisionar frontend, backend e PostgreSQL em ambientes separados.
- [ ] Configurar `VITE_API_URL` para a API do ambiente e CORS com origens exatas.
- [ ] Aplicar migrations, incluindo `0006_frontend_resources`.
- [ ] Usar credenciais de banco sem privilégios de superusuário/BYPASSRLS.
- [ ] Configurar HTTPS, gestão de secrets, backups, monitoramento e plano de rollback.
- [ ] Migrar refresh token para cookie HttpOnly/Secure/SameSite com proteção CSRF.
- [ ] Revisar LGPD, RBAC, auditoria e retenção antes de dados reais de pacientes.
- [ ] Criar testes E2E autenticados contra staging, sem usar dados pessoais reais.
- [ ] Validar separadamente os módulos clínicos/laboratoriais ainda simulados antes de habilitá-los operacionalmente.

## Critério para declarar deploy pronto

Só declarar ambiente pronto após URL publicada, health check aprovado, migrations aplicadas, autenticação e autorização verificadas, CORS/HTTPS configurados, isolamento de tenant testado e smoke tests executados contra o ambiente real.
