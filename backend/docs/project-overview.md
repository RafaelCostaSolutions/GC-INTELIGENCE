# GC Intelligence — Documento de Projeto do Backend

**Documento:** visão geral técnica, funcional e de implementação  
**Produto:** GC Intelligence  
**Repositório:** `RafaelCostaSolutions/GC-INTELIGENCE`  
**Escopo desta revisão:** backend implementado e documentado até 30/11/2026  
**Situação:** documentação consolidada na branch `feature/be40-be47-laboratory-core`, associada à PR #10

---

## 1. Objetivo do produto

O GC Intelligence é o produto de gestão e inteligência operacional da GottCured Health Tech. O backend fornece serviços para instituições de saúde, incluindo hospitais, clínicas, laboratórios de diagnóstico e laboratórios veterinários.

A proposta técnica é oferecer uma plataforma modular, multi-institucional e auditável, capaz de integrar processos administrativos, operacionais e clínicos. A arquitetura atual é um **monólito modular**: módulos de domínio separados compartilham uma API, uma camada de persistência e mecanismos transversais de autenticação, autorização, isolamento de dados, auditoria e observabilidade.

O backend é uma parte do GC Intelligence; não representa sozinho todo o produto GC nem substitui as interfaces frontend, os sistemas de terceiros ou os processos de validação clínica e regulatória.

## 2. Princípios e decisões arquiteturais

### 2.1 Stack

| Camada | Tecnologia |
|---|---|
| Linguagem | Python 3.12 |
| API | FastAPI |
| Validação/contratos | Pydantic v2 |
| ORM | SQLAlchemy 2 |
| Banco relacional | PostgreSQL 16 |
| Migrações | Alembic |
| Cache/filas auxiliares | Redis 7 |
| Autenticação | JWT, refresh tokens e Argon2id |
| Arquivos | Storage local ou S3-compatible |
| Observabilidade | Logs estruturados, request ID e Prometheus |
| Qualidade | pytest, Ruff e mypy |
| API docs | OpenAPI gerado pelo FastAPI |

### 2.2 Multi-tenancy

- A tabela `hospitals` é o cadastro-raiz de instituições.
- `hospital_id` é a chave canônica de tenant em todas as tabelas pertencentes a uma instituição.
- O campo `institution_type` diferencia hospital, clínica, laboratório diagnóstico e laboratório veterinário.
- Não criar um `clinic_id` paralelo: clínicas e laboratórios também são instituições representadas pelo registro de `hospitals`.
- O tenant é derivado da identidade autenticada. O cliente não pode escolher livremente o `hospital_id` para consultar ou gravar dados.
- PostgreSQL Row-Level Security (RLS) complementa os filtros da API. As tabelas institucionais devem possuir políticas de isolamento.
- A role de runtime `gc_app` deve operar sem privilégios de superusuário e sem `BYPASSRLS`. A credencial de migração é separada da credencial de runtime.

### 2.3 Segurança, auditoria e integridade

- Rotas protegidas por autenticação e controle de permissões por perfil.
- Operações sensíveis registram auditoria com tenant, ator, ação, recurso e metadados necessários.
- Evitar gravar conteúdo clínico, tokens, senhas ou segredos em logs/auditoria.
- Dados que exigem preservação histórica devem usar trilhas append-only ou versionamento, em vez de sobrescrever silenciosamente o estado anterior.
- Exclusões de cadastros operacionais devem preferir desativação lógica quando aplicável.
- Erros da API seguem o contrato `{code, message}`, sem expor stack traces ou detalhes internos ao cliente.
- Uploads validam conteúdo, tamanho e hash. HMAC-SHA256 é usado como mecanismo técnico de integridade/atribuição; não equivale a assinatura digital qualificada ICP-Brasil.

### 2.4 Integrações externas

A arquitetura deve separar o domínio GC dos protocolos e fornecedores externos por interfaces/adaptadores. Uma integração só pode ser considerada operacional quando houver adaptador concreto, credenciais gerenciadas com segurança, configuração, testes de contrato, tratamento de falhas e observabilidade.

Enquanto isso não existir, o sistema deve persistir o estado interno e declarar claramente que a transmissão externa não foi realizada. Não simular sucesso de comunicação real.

## 3. Evolução implementada por frentes de trabalho

A tabela resume o escopo tratado nas frentes de backend e as evidências documentais existentes. O status de PR deve ser interpretado junto da situação de branches descrita na seção 7.

| Frente | Escopo | Principais capacidades |
|---|---|---|
| PR #7 — GC-03 a GC-14 | Fundação de módulos de gestão | Autenticação, refresh/revogação, RBAC, financeiro, auditoria, relatórios e webhooks assinados |
| PR #8 — BE-05/06/07 e GC-05/08/09/10/15 | Hardening e operação | Multi-tenancy/RLS, observabilidade, upload e integridade, equipamentos, manutenção, alertas e indicadores |
| PR #9 — BE-10 a BE-15 e GC-20 a GC-26 | Fluxos clínicos | Pacientes, profissionais, especialidades, agenda, atendimento, prontuário, prescrição, alergias, regras locais de interação, solicitações de exames e notificações WhatsApp |
| PR #10 — BE-40 a BE-47 | Operação laboratorial | Catálogo, convênios, pacotes, pedidos, autorização, laboratórios de apoio, coleta, rastreabilidade e descarte |

### 3.1 Autenticação e administração (GC-03/04 e GC-11 a GC-14)

A fundação contempla autenticação por JWT, renovação e revogação de refresh tokens, recuperação de senha com token de uso único, controle de tentativas, perfis e permissões, administração institucional, módulos financeiros, auditoria, relatórios e webhooks assinados.

**Dependências para operação real:** serviço SMTP para recuperação de senha; gestão segura das chaves; configuração de endpoints e segredos dos consumidores de webhook; validação contábil/fiscal dos processos financeiros. O resumo financeiro não substitui sistema contábil ou faturamento fiscal.

### 3.2 Operação, equipamentos e observabilidade (BE-05/06/07; GC-05/08/09/10/15)

- **Equipamentos:** cadastro de patrimônio por instituição, categoria, fabricante/modelo, localização, criticidade, situação e desativação lógica.
- **Manutenção:** ocorrências preventivas/corretivas com agenda, status, fornecedor, custo e conclusão. A primeira versão trabalha com ocorrências individuais; recorrência automática e ordens de serviço avançadas exigem evolução.
- **Alertas:** registro, severidade, reconhecimento e resolução. Regras automáticas, notificações e escalonamento dependem de critérios e integrações adicionais.
- **Indicadores:** consolidação descritiva de equipamentos, manutenções, alertas e valores pagos. Não são previsões de IA.
- **Observabilidade:** logs JSON, correlação por `X-Request-ID`, métricas Prometheus e health checks.
- **Arquivos:** validação de tipo por conteúdo, tamanho, SHA-256 e storage local ou S3-compatible.

### 3.3 Fluxos clínicos (BE-10 a BE-15; GC-20 a GC-26)

- **Pacientes:** CRUD, busca por nome/CPF e desativação lógica.
- **Profissionais:** cadastro, especialidades e vínculos institucionais.
- **Agenda:** salas, agendamentos, check-in, início e conclusão de atendimento; verificação de conflito de profissional/sala.
- **Prontuário:** atendimentos e notas clínicas com trilha cronológica; notas não devem ser tratadas como conteúdo editável sem histórico.
- **Prescrição:** criação, consulta, modelos, alergias, regras locais de interação e assinatura técnica; prescrições assinadas são protegidas contra alteração.
- **Solicitações de exames:** registro e ciclo de status com instituição de destino.
- **WhatsApp:** fila de notificações genéricas para consulta autenticada no portal; requer consentimento registrado e credenciais da Meta.

**Limites clínicos/regulatórios:** regras de interação são locais e precisam de revisão profissional; não formam base farmacológica completa. A numeração interna de receitas especiais não substitui numeração/talonário oficial. HMAC não é ICP-Brasil. Não utilizar alertas como decisão clínica autônoma.

## 4. Núcleo operacional de laboratório — BE-40 a BE-47

Esta frente amplia as solicitações de exame existentes para um fluxo laboratorial operacional. O escopo está associado às histórias Jira GC-146 a GC-153.

| Requisito | História Jira | Escopo implementado |
|---|---|---|
| BE-40 — Catálogo de exames | GC-146 | Exames, áreas, referências, preparo, pesquisa/filtros e histórico de versões |
| BE-41 — Pacotes e preços por convênio | GC-147 | Convênios, preços por vigência, pacotes/perfis e preço de pacote por convênio |
| BE-42 — Laboratórios de apoio | GC-148 | Encaminhamento persistente, fila lógica, confirmação de envio, referência externa e resultado vinculado |
| BE-43 — Pedido digital e prioridade | GC-149 | Pedido com paciente, solicitante, exames/pacotes e prioridade; fila ordenada por prioridade |
| BE-44 — Elegibilidade e autorização | GC-150 | Estado de autorização, bloqueio de agendamento enquanto pendente/negada, histórico de consultas e falhas |
| BE-45 — Agendamento | GC-151 | Agendar, remarcar, cancelar, impedir duplicidade e manter histórico imutável |
| BE-46 — Coleta e etiquetas | GC-152 | Amostras, código de barras, eventos, localização e geração de payload ZPL |
| BE-47 — Recebimento, transporte e descarte | GC-153 | Recebimento, transporte, recoleta, política de retenção e autorização gerencial para descarte |

### 4.1 Modelo de domínio laboratorial

O conjunto de entidades introduzido nas migrations 0011–0014 cobre:

- Catálogo: exames, convênios, preços, pacotes/perfis e laboratórios de apoio.
- Pedidos: pedido digital, exames associados, pacotes e prioridade.
- Autorização: consultas, status, provedor, protocolo/referência externa e metadados sanitizados.
- Encaminhamento: laboratório de apoio, adaptador, fila, estado de envio, referência externa e retorno.
- Agenda: agendamento de coleta e histórico append-only de agendar/remarcar/cancelar.
- Amostras: identificação, código de barras, tipo, localização e eventos de cadeia de custódia.
- Políticas: retenção por tipo de amostra, exigência de autorização e registro de aprovação de descarte.
- Histórico do catálogo: snapshots de referências e preparo anteriores.

As entidades são tenant-scoped. As migrations ativam RLS no PostgreSQL para as tabelas novas.

### 4.2 Regras operacionais relevantes

1. Pedidos associados a convênio começam com autorização pendente, salvo regra explicitamente aplicável, e não podem ser agendados enquanto não estiverem autorizados ou dispensados de autorização.
2. Preços são avaliados pela vigência. Quando há preço de pacote vigente para o convênio, ele é utilizado; caso contrário, o fluxo pode calcular pelos preços individuais dos exames.
3. Um pedido não pode manter mais de um agendamento ativo de coleta.
4. Remarcações e cancelamentos exigem motivo e registram horário anterior/novo, ator e data.
5. O código de barras identifica a amostra e seus eventos; a API fornece payload ZPL, mas não realiza impressão física.
6. Recebimento, transporte, recoleta e descarte devem atualizar a cadeia de custódia e registrar eventos.
7. Descarte controlado verifica a política de retenção e autorização exigida. Na ausência de política específica, a implementação usa retenção padrão de 24 horas; esse padrão precisa de validação do responsável técnico.
8. Tentativas de integração não disponíveis devem ser persistidas/auditadas e não podem ser apresentadas como transmissão bem-sucedida.

### 4.3 Interfaces preparadas para integrações futuras

Os contratos internos estão em `app/modules/lab_adapter_contracts.py`:

- `InsurerEligibilityAdapter`: elegibilidade e autorização de convênios.
- `SupportLaboratoryAdapter`: envio de pedidos e recebimento de resultados de laboratórios de apoio.
- `LabelPrinterAdapter`: emissão/encaminhamento de etiquetas para impressoras.

A entrega inclui contratos e persistência de estados, não adaptadores reais de fornecedores.

| Integração | Estado atual | O que falta para operação real |
|---|---|---|
| Operadoras / TISS | Simulação e histórico; chamada real indisponível (HTTP 501) | Contrato da operadora, credenciais, adaptador TISS, homologação e testes |
| Laboratório de apoio | Encaminhamento persistido e fila lógica; confirmação por endpoint | Worker/adaptador REST, HL7 ou FHIR, endpoint, credenciais, mapeamento e homologação |
| Impressora | Payload ZPL gerado | Frontend/dispositivo, driver/protocolo e teste com modelo físico |
| WhatsApp | Fluxo de notificação preparado | Credenciais Meta, consentimento, templates/regras e portal autenticado |
| Storage externo | Suporte S3-compatible | Bucket, credenciais de serviço, políticas e monitoramento |

Nenhum segredo deve ser armazenado em texto puro no banco. A configuração registra apenas uma referência ao cofre de segredos.

## 5. Migrações e organização do código

As migrations identificadas na cadeia atual são:

| Migration | Conteúdo |
|---|---|
| 0001–0004 | Tabelas iniciais, autenticação, arquivos e RLS |
| 0005 | Hardening multi-tenant e observabilidade |
| 0006–0008 | Módulos GC-03/14, auditoria imutável e permissões |
| 0009 | Equipamentos, manutenção e alertas |
| 0010 | Fluxos clínicos |
| 0011 | Núcleo laboratorial |
| 0012 | Integrações laboratoriais e políticas |
| 0013 | Preços de pacotes por convênio |
| 0014 | Histórico de agendamento de coleta |

Arquivos principais do módulo laboratorial:

- `app/modules/lab_models.py`: entidades principais de catálogo, pedidos, agenda e amostras.
- `app/modules/lab.py`: rotas do fluxo laboratorial.
- `app/modules/lab_integration_models.py`: persistência de integrações, autorizações, políticas e histórico.
- `app/modules/lab_integrations.py`: rotas de configuração, autorização, encaminhamento e descarte controlado.
- `app/modules/lab_adapter_contracts.py`: contratos dos adaptadores.
- `app/api/v1/router.py`: registro dos routers.
- `migrations/versions/0011_laboratory_core.py` a `0014_lab_collection_history.py`: evolução do schema.
- `tests/test_lab_integrations.py`: testes dos fluxos e regras laboratoriais.

## 6. Testes, validação e qualidade

A validação automatizada reportada para a cabeça da branch da PR #10 em 30/11/2026:

- Migrations PostgreSQL: aprovadas no CI.
- Ruff: aprovado.
- mypy: aprovado.
- Testes do backend: **63 passaram**, com 1 aviso de depreciação relacionado ao Starlette TestClient.
- CI do commit `57eb4d95cc31d0745fe142bbe6e76feda2326ef4`: concluído com sucesso.

Comandos de referência para execução local:

```bash
pytest -v
ruff check app tests migrations
mypy app
```

Os testes com SQLite são úteis para a lógica da aplicação, mas não substituem testes reais de RLS com PostgreSQL e role não privilegiada. Não usar dados reais de pacientes em ambientes de teste.

## 7. Estado de branches, PRs e integração

Estado verificado em 30/11/2026:

| PR | Estado no GitHub | Branch base | Observação |
|---|---|---|---|
| #7 | Fechada, não merged | `main` | Fundação GC-03 a GC-14 |
| #8 | Fechada, não merged | `feature/gc-03-14-core-modules` | Empilhada sobre a branch da PR #7 |
| #9 | Fechada, não merged | `feature/be06-be07-gc05-gc08-gc09-gc10-gc15` | Empilhada sobre a branch da PR #8 |
| #10 | Aberta, Draft | `feature/be10-be14-clinical-workflows` | Empilhada sobre a branch da PR #9 |

**Atenção:** PRs fechadas sem merge não incorporam automaticamente suas alterações à branch base. Portanto, as frentes #7–#10 não devem ser consideradas integradas à `main`. Antes de uma entrega integrada, é necessário revisar/reabrir as PRs ou definir uma estratégia explícita de recuperação e merge na ordem correta. Não fazer merge automático nem alterar a estratégia sem aprovação do responsável pelo projeto.

A documentação criada nesta revisão também está na branch da PR #10. Ela só estará na branch principal após a integração aprovada.

## 8. Pendências e próximos passos

### 8.1 Integrações e homologação

- Implementar e homologar adaptador de operadora/TISS.
- Implementar worker e adaptadores dos laboratórios de apoio conforme contratos dos parceiros.
- Integrar impressão ZPL ao frontend e a um dispositivo real.
- Configurar cofre de segredos, SMTP, WhatsApp e storage externo conforme o ambiente.
- Definir monitoramento, retentativas, idempotência, dead-letter/reprocessamento e alertas operacionais das integrações.

### 8.2 Validação de negócio e regulatória

- Validar regras de autorização e faturamento com cada convênio.
- Validar retenção, recoleta, transporte e descarte com o responsável técnico e normas aplicáveis.
- Revisar catálogo, preparo e referências de exames com profissionais responsáveis.
- Definir política de consentimento, acesso, retenção, exportação e descarte de dados pessoais e clínicos.
- Revisar assinatura de prescrições e documentos com requisitos dos conselhos e legislação aplicável.

### 8.3 Engenharia e produto

- Revisar critérios de aceite de cada história Jira e registrar subtarefas quando necessário.
- Completar testes de regras de negócio e testes de RLS por tenant.
- Verificar concorrência de agenda, transições inválidas de estado, idempotência e consistência transacional.
- Evoluir filas e adaptadores para execução assíncrona monitorada.
- Implementar no frontend as telas, permissões, impressão, portal do paciente e fluxos operacionais correspondentes.
- Planejar ambiente de staging, migração de dados, backups e recuperação antes de produção.

## 9. Documentação complementar

- [README do backend](../README.md)
- [Modelo de dados](database.md)
- [Cobertura do backlog](backlog-coverage.md)
- [APIs operacionais](operations-api.md)
- [Fluxos clínicos](clinical-workflows.md)
- [Integrações laboratoriais](laboratory-integrations.md)

---

## 10. Controle do documento

Este documento consolida decisões arquiteturais, capacidades implementadas, limites conhecidos, evidências de validação e dependências externas discutidas durante o desenvolvimento do backend GC Intelligence. Deve ser atualizado sempre que uma mudança de arquitetura, contrato de API, regra de negócio, migration, integração ou estado de entrega alterar o que está descrito aqui.

**Regra de rastreabilidade:** distinguir sempre entre (1) código implementado, (2) testes executados, (3) integração externa homologada, (4) PR integrada e (5) funcionalidade implantada. Uma dessas condições não implica automaticamente as demais.
