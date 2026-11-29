# GC Intelligence — Arquitetura oficial do backend

**Status:** baseline arquitetural para orientar a implementação inicial.  
**Escopo:** API de gestão para hospitais, clínicas e laboratórios.  
**Princípio:** segurança, modularidade e evolução incremental, sem complexidade prematura.

## 1. Decisão arquitetural

Adotar um **monólito modular**: uma aplicação FastAPI e um deploy, organizados por domínios de negócio com limites explícitos. Isso reduz custo operacional e permite evoluir para serviços separados apenas quando houver evidência de necessidade (escala independente, isolamento regulatório ou gargalo mensurável).

Não adotar microserviços, Kubernetes, CQRS ou event streaming nesta fase.

## 2. Stack padrão

| Camada | Decisão |
|---|---|
| Runtime | Python 3.12 |
| HTTP | FastAPI, REST, prefixo /api/v1 |
| Contratos | Pydantic v2 e OpenAPI |
| Banco transacional | PostgreSQL 16 |
| ORM/conexão | SQLAlchemy 2 + psycopg 3; sessão síncrona inicialmente |
| Schema/migrations | Alembic; migrations revisadas em PR |
| Cache | Redis 7; nunca fonte de verdade |
| Arquivos | S3-compatible; metadados no PostgreSQL |
| Testes | pytest + HTTPX; PostgreSQL real na integração |
| Qualidade | Ruff, mypy e GitHub Actions |
| Empacotamento | Docker; Docker Compose no desenvolvimento |

A sessão SQLAlchemy síncrona é deliberada para manter o fluxo simples e previsível. Não misturar drivers síncronos e assíncronos na mesma camada. Reavaliar apenas com métricas de carga.

## 3. Organização do repositório

O frontend atual permanece na raiz durante a transição. Todo o código Python pertence a backend/; não colocar Python em src/, reservado ao React/TypeScript.

```text
/
├── src/                         # Frontend React/TypeScript existente
├── backend/
│   ├── app/
│   │   ├── api/v1/              # Rotas e contratos HTTP
│   │   ├── core/                # Configuração, segurança, logging
│   │   ├── db/                  # Engine, sessão, base ORM, tenant
│   │   ├── modules/
│   │   │   ├── identity/        # Usuários, autenticação, RBAC
│   │   │   ├── organizations/   # Instituições e unidades
│   │   │   ├── patients/
│   │   │   ├── professionals/
│   │   │   ├── scheduling/
│   │   │   ├── inventory/
│   │   │   ├── pharmacy/
│   │   │   ├── finance/
│   │   │   ├── laboratory/
│   │   │   ├── reports/
│   │   │   └── audit/
│   │   └── main.py
│   ├── migrations/
│   ├── tests/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── requirements.txt
│   └── README.md
├── docs/
└── .github/workflows/
```

Os nomes de módulos são domínios previstos, não obrigação de implementar todos no primeiro ciclo. Criar cada módulo quando houver requisito e critérios de aceite. Dentro de cada módulo, usar router, schemas, models, service e repository quando necessários; não criar camadas vazias.

## 4. Multi-tenancy e segurança dos dados

Modelo inicial: **shared database / shared schema**, com tenant_id UUID em toda entidade pertencente a uma instituição. Uma instituição pode ter várias unidades; distinguir organização e unidade quando o domínio exigir.

Defesa em profundidade:
1. Identidade autenticada determina as instituições às quais o usuário pertence.
2. RBAC valida papel/permissão; tenant scope valida a instituição ativa.
3. Serviços e repositórios recebem o contexto do tenant explicitamente.
4. PostgreSQL RLS restringe SELECT, INSERT, UPDATE e DELETE.
5. A conexão da aplicação usa papel sem superuser e sem BYPASSRLS.
6. Avaliar FORCE ROW LEVEL SECURITY nas tabelas protegidas.
7. Definir contexto por transação com set_config('app.current_tenant_id', tenant_id, true); nunca usar variável persistente de sessão em pool.

Exemplo de política (adaptar por tabela em migration):

```sql
ALTER TABLE patient ENABLE ROW LEVEL SECURITY;
ALTER TABLE patient FORCE ROW LEVEL SECURITY;

CREATE POLICY patient_tenant_isolation ON patient
USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
```

A política deve falhar fechada quando o contexto não existir. Testes obrigatórios: tenant A não lê nem altera tenant B; INSERT com tenant divergente é bloqueado; contexto não vaza entre sessões; papel da aplicação não contorna RLS.

Nunca confiar em tenant_id enviado no body/query/header sem validar a associação com a identidade autenticada.

## 5. Identidade, autenticação e autorização

- Senhas: Argon2id.
- Access token JWT curto (15 minutos por padrão).
- Refresh token rotativo, persistido apenas como hash, com detecção de reutilização e revogação da família.
- Claims mínimas: sub, iat, exp, jti; tenant ativo validado no servidor.
- RBAC inicial: Gestor, Médico, Enfermeiro, Recepcionista, Técnico de Laboratório e Administrador; permissões granulares por recurso/ação.
- Não implementar autorização somente no frontend.
- MFA e SSO podem ser adicionados após a fundação de identidade.

## 6. Banco de dados e integridade

PostgreSQL é a fonte de verdade transacional. Usar UUIDs para identificadores públicos; timestamps UTC; constraints e foreign keys no banco; índices para consultas por tenant; transações explícitas em operações multi-entidade.

Entidades clínicas devem ser modeladas com minimização de dados e histórico adequado. Exclusão lógica (deleted_at) apenas onde houver justificativa de negócio/retensão; soft delete não substitui requisitos legais de retenção.

Toda mudança de schema é migration Alembic revisada. Nunca alterar schema manualmente em produção.

## 7. API, erros e observabilidade

- Prefixo versionado /api/v1; contratos Pydantic explícitos.
- Erro padronizado: { "code": "...", "message": "...", "request_id": "..." }.
- Logs estruturados com request ID, usuário/tenant quando disponíveis e sem dados clínicos, tokens, senhas ou payloads sensíveis.
- Auditoria de negócio separada dos logs técnicos: ator, ação, entidade, instante, tenant e metadados mínimos.
- Health: liveness independente de dependências; readiness verifica PostgreSQL e, futuramente, Redis/storage.

## 8. Processamento assíncrono e integrações

Não adicionar fila antes de existir caso de uso real. Para tarefas demoradas (laudos, notificações, relatórios ou processamento de arquivos), introduzir worker separado usando Redis como broker ou serviço gerenciado, com idempotência, retry limitado e dead-letter strategy. Redis não substitui persistência transacional.

Arquivos/laudos ficam em storage S3-compatible; banco guarda metadados, hash, tamanho, tipo, tenant e chave do objeto. Usar URLs assinadas curtas e validação de MIME/tamanho; avaliar antivírus conforme o fluxo.

## 9. Ambientes e CI/CD

- Desenvolvimento: Docker Compose.
- CI: lint, tipagem, testes unitários e integração com PostgreSQL 16.
- Staging: migrations e smoke tests antes de promover.
- Produção: imagem imutável, secrets em secret manager, migrations como etapa controlada, backup e restore testados.
- Nunca armazenar secrets no Git.
- Deploy independente do frontend; não acoplar build React a mudanças exclusivas do backend.

## 10. Critérios mínimos de PR

Todo PR de backend deve:
- seguir backend/ e não duplicar implementação;
- incluir testes e migrations quando aplicável;
- validar autorização e isolamento de tenant;
- documentar novas variáveis/configurações;
- não registrar dados sensíveis;
- passar CI;
- descrever impacto, riscos e procedimento de rollback.

## 11. Plano de implementação

1. Fundação: configuração, conexão DB, migrations, Docker, health checks e CI.
2. Identidade: instituições/unidades, usuários, memberships, autenticação, refresh rotation e RBAC.
3. Segurança multi-tenant: contexto transacional, RLS por tabela e testes negativos.
4. Domínios prioritários do piloto: selecionar com o negócio antes de modelar dados clínicos.
5. Auditoria, relatórios, storage e integrações conforme requisitos.
6. Observabilidade e workers conforme carga e casos de uso reais.

**Importante:** esta decisão define padrões e fundação técnica. Não significa que autenticação, RBAC, RLS para todas as tabelas, auditoria ou módulos clínicos já estejam implementados.
