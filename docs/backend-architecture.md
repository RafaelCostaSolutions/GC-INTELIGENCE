# GC Intelligence — Arquitetura oficial do backend

**Status:** baseline técnica com consolidação das implementações já existentes nas branches de GC-2, GC-3, GC-4, GC-5 e GC-6.  
**Escopo:** hospitais, clínicas e laboratórios.  
**Objetivo:** preservar código funcional e evoluí-lo sem manter implementações concorrentes.

## 1. Arquitetura

Adotar um **monólito modular** com FastAPI: um processo/deploy da API, domínios separados e dependências explícitas. Não adotar microserviços, Kubernetes, CQRS ou event streaming nesta fase.

O frontend React/TypeScript permanece em `/src`. Todo o Python fica em `/backend`. A API pública é versionada em `/api/v1`.

O código consolidado das entregas anteriores foi inicialmente colocado em `backend/app/legacy/` para preservar os módulos e seus testes sem reescrever a lógica de uma vez. Esse diretório é uma camada transitória de compatibilidade: novas funcionalidades devem nascer em módulos de domínio sob `backend/app/modules/`; a migração do código consolidado para esses módulos será incremental, com testes de regressão.

## 2. Stack oficial

| Camada | Tecnologia |
|---|---|
| Runtime | Python 3.12 |
| API | FastAPI + REST + OpenAPI |
| Contratos | Pydantic v2 |
| Banco | PostgreSQL 16 |
| ORM/driver | SQLAlchemy 2 + psycopg 3 |
| Migrations | Alembic |
| Autenticação | JWT (PyJWT) + Argon2id |
| Refresh/reset | tokens opacos aleatórios, armazenados como SHA-256 |
| Cache/filas futuras | Redis 7 (não é fonte de verdade) |
| Arquivos | armazenamento local na fase atual; S3-compatible como evolução |
| Testes | pytest + HTTPX; PostgreSQL para testes específicos de RLS |
| Qualidade | Ruff, mypy e GitHub Actions |
| Execução | Docker e Docker Compose |

## 3. Modelo institucional e multi-tenancy

**Decisão de compatibilidade:** o código já implementado usa a tabela `hospitals` e a FK inteira `hospital_id`. Essa é a chave de tenant da primeira versão. Não introduzir `tenant_id` UUID em paralelo agora, pois isso duplicaria o conceito e exigiria migração coordenada de tabelas, repositórios, autenticação e RLS.

A tabela `hospitals` representa, nesta fase, a instituição cliente. Para atender clínicas e laboratórios, o próximo ajuste de domínio deverá adicionar um tipo institucional (hospital, clínica, laboratório diagnóstico ou laboratório veterinário) e depois, em migration própria, renomear/generalizar a entidade para `organizations` se isso for aprovado. Não renomear tabelas existentes manualmente.

O usuário autenticado determina seu `hospital_id`; o backend não confia no valor enviado no corpo. Se o cliente enviar `X-Hospital-Id` divergente, a API rejeita a requisição. Os repositórios de pacientes, profissionais e laudos filtram por esse escopo.

### PostgreSQL RLS

As migrations habilitam RLS em `patients`, `professionals` e `laudo_files`, com `USING` e `WITH CHECK` usando `current_setting('app.current_hospital_id', true)`. O contexto é configurado pela dependência de tenant após autenticação.

Nesta implementação, o contexto é de sessão (`set_config(..., false))), porque os repositórios existentes fazem `commit` dentro da requisição; uma configuração transacional seria descartada no primeiro commit. A dependência `get_db` deve limpar o contexto em `finally` antes de devolver a conexão ao pool. A role de runtime não pode ser superuser nem ter `BYPASSRLS`.

**Limitação atual:** RLS ainda não cobre usuários e tabelas de tokens; a autenticação precisa consultar usuários antes de resolver o tenant. O isolamento dessas tabelas requer desenho específico, não aplicação automática da mesma policy.

## 4. Funcionalidades já existentes e consolidadas

| Capacidade | Estado no código consolidado | Observações |
|---|---|---|
| Instituições | Implementada | CRUD inicial de hospitais/instituições |
| Usuários | Implementada | vínculo a hospital e papel |
| Pacientes | Implementada | CRUD, unicidade de CPF por instituição e desativação lógica |
| Profissionais | Implementada | CRUD, registro profissional único por instituição |
| Login | Implementado | JWT access token |
| Refresh token | Implementado | rotação e hash persistido |
| Logout | Implementado | revoga refresh token |
| Recuperação de senha | Implementada em base | token de uso único e expiração; envio de e-mail ainda não integrado |
| RBAC | Implementado | papéis admin, gestor, médico, enfermeiro, recepcionista e técnico de laboratório |
| Escopo multi-tenant | Implementado na API | tenant resolvido a partir do usuário autenticado |
| PostgreSQL RLS | Migration implementada | integração depende de executar migration e validar com role não privilegiada |
| Erros padronizados | Implementados | `{code, message}`; request ID no header |
| Logs de requisição | Implementados | JSON, request ID, método, caminho, status e duração; sem body |
| Upload de laudo | Implementado em base | armazenamento local, tamanho limitado, hash SHA-256 |
| Assinatura/verificação | Implementada em base | HMAC associado ao hash e usuário; **não equivale a assinatura qualificada ICP-Brasil** |
| Resumo financeiro | Apenas protótipo | endpoint atual retorna valores demonstrativos fixos |
| S3 | Não integrado | dependência e configuração são preparação, não funcionalidade pronta |

## 5. Segurança e controles

- Senhas com Argon2id.
- Access token JWT com expiração curta; refresh token opaco rotativo e persistido como hash.
- Não registrar tokens, senhas, conteúdo de laudos, dados clínicos ou dados pessoais em logs.
- Não expor exceções internas ao cliente.
- Upload com nome gerado pelo servidor, limite de tamanho, validação de tipo declarada e hash de integridade.
- Cadastro público e provisionamento de instituição devem ficar desabilitados em produção até existir fluxo de convite/administração seguro.
- CORS deve listar somente as origens reais do frontend por ambiente.
- RLS deve ser validado usando role sem superuser/BYPASSRLS.

## 6. Organização do repositório

```text
/
├── src/                         # Frontend React/TypeScript
├── backend/
│   ├── app/
│   │   ├── api/v1/              # Composição das rotas versionadas
│   │   ├── core/                # Configuração, logging e erros
│   │   ├── db/                  # Engine, sessões, base ORM e tenant
│   │   ├── modules/             # Novos módulos por domínio
│   │   ├── legacy/              # Código consolidado das entregas anteriores
│   │   └── main.py
│   ├── migrations/versions/     # Histórico Alembic
│   ├── tests/                   # Testes da fundação e testes consolidados
│   └── requirements.txt
└── docs/
```

Novos módulos devem seguir limites por domínio: identity, organizations, patients, professionals, scheduling, inventory, pharmacy, finance, laboratory, reports e audit. Não criar camadas vazias; cada módulo implementa apenas router, schemas, models, service e repository de que realmente precisa.

## 7. Banco e migrations

As migrations existentes `0001` a `0004` criam instituições, usuários, profissionais, pacientes, refresh/reset tokens, arquivos de laudo e policies RLS. A aplicação de migrations deve ocorrer por Alembic, nunca por alteração manual do banco em produção.

Comandos (executar a partir de `backend/`):
- `alembic upgrade head`
- `alembic revision --autogenerate -m "descricao"` (revisar SQL antes de aceitar)
- `alembic downgrade -1` (somente após avaliar impacto)

Não editar migrations já aplicadas em ambientes compartilhados.

## 8. CI e testes

O CI executa Ruff, mypy e pytest. A suíte de API usa banco isolado para evitar que os testes alterem dados de desenvolvimento. Os testes específicos de RLS devem apontar `GC_RLS_TEST_DATABASE_URL` para um PostgreSQL descartável e usar uma role sem privilégios elevados.

## 9. Próximas evoluções reais

1. Validar a suíte completa e as migrations em PostgreSQL.
2. Fechar o provisionamento de instituições/usuários para produção (convites, papéis administrativos e bootstrap seguro).
3. Adicionar tipo institucional e generalizar a entidade `hospitals` sem quebrar os dados existentes.
4. Completar auditoria de negócio (os logs HTTP atuais não substituem audit trail).
5. Integrar e-mail para recuperação de senha.
6. Substituir storage local por S3-compatible com URLs assinadas e metadados.
7. Conectar os módulos frontend ao contrato REST; o frontend ainda usa `POST /actions` e não está adaptado à API REST tipada.
8. Implementar domínios operacionais do piloto e substituir dados demonstrativos por persistência real.

Esta arquitetura descreve o que já foi consolidado e distingue explicitamente protótipos, bases parciais e funcionalidades efetivamente implementadas.
