# Arquitetura de deploy e CI/CD — GC Intelligence

## Componentes e estado atual

| Componente | Tecnologia | Estado verificável |
|---|---|---|
| Frontend | React 18, TypeScript, Vite | Código versionado em `src/`; build e typecheck executados no CI |
| Backend | FastAPI, Python 3.12 | API versionada em `/api/v1`; testes, Ruff e mypy no CI |
| Banco | PostgreSQL 16, SQLAlchemy 2, Alembic | Migrations executadas no CI; isolamento multi-tenant/RLS testado |
| Cache | Redis 7 | Serviço disponível no CI; uso em produção depende da configuração do ambiente |
| Browser tests | Playwright + Chromium | Testes E2E de navegação Clínica/Laboratório executados no CI |

## Ambientes

| Ambiente | Estado |
|---|---|
| Desenvolvimento | Execução local documentada nos READMEs do frontend e backend |
| Homologação (staging) | Ainda não há URL/API de homologação validada e publicada |
| Produção | Não configurada; não publicar dados reais de saúde antes de concluir autenticação, autorização, CORS, LGPD, monitoramento e infraestrutura |

A existência de workflows de CI não comprova deploy. Não considerar a branch `main` como staging nem presumir que a Vercel esteja conectada sem evidência de configuração.

## Pipeline de CI

Arquivo: `.github/workflows/ci.yml`.

Em Pull Requests para `main` e pushes em `main`, o workflow:

1. Detecta alterações no frontend e executa instalação, TypeScript, build Vite e upload do artefato quando aplicável.
2. Executa testes de navegador com Playwright/Chromium: home, navegação para Clínica e Laboratório e abertura dos fluxos de cadastro de pacientes e pedidos/exames.
3. Executa migrations no PostgreSQL 16, Ruff, mypy e pytest do backend com PostgreSQL e Redis.

O job de browser tests é uma validação funcional de smoke, não uma cobertura completa das 92 telas nem teste de aceitação clínica.

## Configuração do frontend

O frontend atualmente chama `POST actions` por meio de `src/services/api.ts`. Essa chamada não corresponde às rotas REST atualmente publicadas pelo backend em `/api/v1`. Não configurar `VITE_API_URL` como se a integração já estivesse pronta: primeiro é necessário concluir o contrato e o adaptador descritos em `arquitetura-frontend.md`.

Quando a integração for implementada, a URL base deverá ser configurada por ambiente e as variáveis expostas ao Vite não poderão conter segredos. Tokens, credenciais e chaves privadas nunca devem ser incluídos no bundle do frontend.

## Backend e CORS

O backend configura CORS em `backend/app/main.py`, usando `cors_origins` de `backend/app/core/config.py`. O valor atual padrão é apenas `http://localhost:5173`. Os domínios reais de preview/staging deverão ser explicitamente configurados antes de conectar o frontend hospedado.

O backend obtém o tenant do JWT; o frontend não deve escolher livremente o `X-Hospital-Id`. O backend rejeita tentativas de selecionar instituição diferente daquela vinculada ao usuário autenticado.

## Pendências de deploy

- [ ] Definir e provisionar hospedagem do backend e PostgreSQL.
- [ ] Criar ambientes separados de desenvolvimento, homologação e produção.
- [ ] Configurar CORS com origens explícitas de cada ambiente.
- [ ] Definir pipeline de deploy, rollback, health checks e gestão de secrets.
- [ ] Validar integração frontend/backend por contrato e testes de ponta a ponta autenticados.
- [ ] Realizar revisão LGPD/segurança antes de qualquer dado real de paciente.
- [ ] Definir política de publicação em produção e tags de release.

## Critério para declarar deploy pronto

Só declarar um ambiente pronto quando a URL estiver publicada e acessível, health check aprovado, variáveis e CORS configurados, migrações aplicadas, autenticação validada e smoke tests executados contra aquele ambiente. CI verde isoladamente não é deploy.
