# Arquitetura do frontend — GC Intelligence

Documento referente à integração frontend/backend na branch `refactor/modularizacao`.

## 1. Aplicação

SPA React 18 + TypeScript + Vite. O ponto de entrada é `src/main.tsx`; `src/App.tsx` compõe os setores Clínica e Laboratório. Os módulos permanecem organizados em `src/modules/`, com componentes compartilhados em `src/components/`.

## 2. Cliente HTTP

O cliente único está em `src/services/api.ts`. O contrato legado `POST /actions` e as operações genéricas `records.list/create/replace` foram removidos do frontend.

- Base URL: `VITE_API_URL`; padrão `/api/v1`.
- Desenvolvimento local: Vite encaminha `/api` para `VITE_API_PROXY`, com padrão `http://127.0.0.1:8000`.
- Requisições JSON usam `Content-Type: application/json`.
- Requisições autenticadas enviam `Authorization: Bearer <access_token>`.
- Erros usam o contrato do backend `{ code, message }` e são propagados para a interface; não há fallback de persistência que simule sucesso.

## 3. Autenticação e sessão

A tela `LoginScreen` autentica em `POST /auth/login`. A API emite access token JWT e refresh token opaco.

- Access token fica somente em memória.
- Refresh token é armazenado exclusivamente em cookie `HttpOnly`, `SameSite=Lax`, restrito ao caminho `/api/v1/auth`; em staging/produção também usa `Secure`.
- O refresh token não é serializado no JSON nem fica acessível ao JavaScript; o backend o rotaciona a cada renovação.
- O frontend envia cookies com `credentials: include`; o backend valida o cabeçalho `Origin` nos endpoints de login, renovação e logout usando `CORS_ORIGINS`.
- Ao recarregar a página, a aplicação tenta `POST /auth/refresh` e valida a sessão com `GET /auth/me`.
- Em resposta 401, o cliente tenta uma única renovação compartilhada e repete a requisição original uma vez.
- O logout chama `POST /auth/logout`, revoga o refresh token e expira o cookie.
- O cadastro público é controlado pelo backend e deve permanecer desabilitado em produção; contas são provisionadas pelo processo administrativo.

**Nota de segurança:** o refresh token não é acessível a JavaScript. `SameSite=Lax` e a validação de `Origin` reduzem a superfície de CSRF; as origens de produção devem ser restritas e configuradas corretamente em `CORS_ORIGINS`. O access token permanece apenas em memória.

## 4. Recursos integrados e contratos

| Uso na interface | Endpoint | Persistência / escopo |
|---|---|---|
| Login | `POST /auth/login` | JWT; usuário vinculado à instituição |
| Renovar sessão | `POST /auth/refresh` | Refresh token rotativo |
| Sessão atual | `GET /auth/me` | Usuário autenticado |
| Preferência do perfil | `GET/PUT /me/preferences/profile` | Por usuário e instituição |
| Estado de alertas | `GET /alerts/states`, `PUT /alerts/states/{alert_id}` | Por usuário e instituição |
| Pacientes | `GET/POST /patients`, `GET/PUT/DELETE /patients/{id}` | Tabela de pacientes; tenant do JWT |
| Dados complementares do prontuário | Campo `clinical_data` no recurso de paciente | JSON vinculado ao paciente e protegido pelo tenant |
| Equipe, escala, metas e repasses | `GET/POST /workforce/records` | Por instituição; RBAC `users:manage`; upsert por tipo + identificador |

O frontend converte os campos de paciente para o contrato REST do backend. Dados complementares do módulo de pacientes são preservados no campo `clinical_data`; campos demográficos principais continuam tipados e normalizados na tabela `patients`.

O módulo Equipe e Produtividade usa os tipos permitidos `profissional`, `escala`, `meta`, `repasse` e `escala_publicada`. O endpoint é específico do domínio workforce e exige permissão de gestão. Não aceita nome de tabela ou coleção arbitrária enviada pelo cliente.

## 5. Multi-tenant e autorização

O frontend não envia nem escolhe `hospital_id`. O backend deriva a instituição do JWT, rejeita tentativa de falsificação via `X-Hospital-Id`, filtra consultas pelo tenant e aplica PostgreSQL Row-Level Security nas tabelas protegidas.

- Preferências e estados de alerta são isolados também por usuário.
- Pacientes são isolados por instituição.
- Registros de equipe são isolados por instituição e exigem `users:manage`.
- A UI não substitui RBAC: cada endpoint valida a permissão no backend.

## 6. Migração de banco

A migration `0006_frontend_resources.py`:
- adiciona `patients.clinical_data`;
- cria `user_preferences`, `alert_states` e `workforce_records`;
- cria índices, restrições únicas e validação de status;
- habilita RLS e política de tenant no PostgreSQL.

Aplicar migrations com `alembic upgrade head` antes de iniciar a versão integrada.

## 7. Limites explícitos da integração

A integração real nesta entrega cobre autenticação, preferências do perfil, estado de alertas, cadastro/atualização/listagem de pacientes e dados de equipe/escala/metas/repasses.

**Os demais módulos de Clínica e Laboratório continuam em modo demonstrativo.** Agendamento, pedidos e resultados de exames, prescrições, estoque, coleta, entrega de laudos, WhatsApp, equipamentos, finanças, dashboards e sugestões de IA ainda não possuem contratos REST implementados. As chamadas antigas foram isoladas em `src/services/demoOnly.ts`, que não realiza requisições HTTP e rejeita explicitamente a operação. Esses módulos mantêm apenas estado local/dados demonstrativos e não devem ser considerados integrados nem usados como fonte operacional. A interface mantém a identificação de dados fictícios para demonstração.

O campo `clinical_data` preserva dados adicionais do cadastro/prontuário nesta fase; ele não substitui a modelagem normalizada e auditável de consultas, prescrições, exames, sinais vitais e documentos. Esses domínios exigem endpoints, schemas, trilha de auditoria e regras de acesso próprias antes de uso clínico.

## 8. Testes

- Backend: `backend/tests/legacy/test_frontend_resources.py` cobre preferências, estados de alerta, workforce, RBAC, persistência de dados complementares de paciente e isolamento multi-tenant.
- Frontend: Playwright cobre login, carregamento da home, busca e navegação para Clínica/Cadastro de Pacientes e Laboratório/Pedidos e Exames.
- CI executa migrations, Ruff, mypy, pytest, typecheck, build e testes de navegador.
