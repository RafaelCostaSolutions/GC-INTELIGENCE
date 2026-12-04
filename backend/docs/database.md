# Modelo de dados — GC Intelligence

## Instituições e tenants

A tabela legada `hospitals` é o cadastro central de instituições clientes. Seu campo `institution_type` aceita `hospital`, `clinic`, `diagnostic_lab` e `veterinary_lab`. Para preservar compatibilidade e evitar duas chaves concorrentes, `hospital_id` é a FK institucional canônica para todos os registros pertencentes a uma instituição, inclusive clínicas e laboratórios. Não criar `clinic_id` paralelo.

Tabelas institucionais: `users`, `patients`, `professionals`, `laudo_files`, `refresh_tokens` e `password_reset_tokens`. Todas possuem `hospital_id`, FK para `hospitals.id`. `hospitals` é o registro raiz global das instituições e, portanto, não recebe FK para si mesma.

## Isolamento no banco

PostgreSQL RLS é aplicado a todas as tabelas institucionais. Policies de leitura e escrita exigem `app.current_hospital_id`. As tabelas de identidade e tokens possuem uma policy adicional de SELECT, habilitada apenas durante a resolução de credenciais (`app.auth_lookup`); operações de escrita continuam exigindo o tenant correto. O contexto de autenticação é ligado e desligado em bloco `try/finally`, e ambos os contextos são limpos antes de devolver conexões ao pool.

A role de runtime `gc_app` não pode ser superuser nem possuir `BYPASSRLS`; a readiness verifica isso. Migrações usam `MIGRATION_DATABASE_URL` com credencial separada. O Compose local cria uma role de desenvolvimento não privilegiada; em produção, provisionar credenciais com secret manager e privilégios mínimos. Os testes de isolamento precisam executar com role não privilegiada.

## Arquivos e assinaturas

Metadados ficam em `laudo_files`; conteúdo é armazenado em disco local ou bucket S3-compatible, com chave aleatória sob prefixo institucional. A API detecta PDF, PNG, JPEG e texto pelo conteúdo, limita tamanho, calcula SHA-256 e valida novamente o hash ao verificar integridade.

A assinatura atual é HMAC-SHA256, vinculada ao hash e ao ID do signatário. É um mecanismo de integridade/atribuição no servidor, não uma assinatura assimétrica com certificado e não substitui assinatura qualificada ICP-Brasil. Em produção, `SIGNING_KEY` separado de `SECRET_KEY` é obrigatório.

## Migrações

A migration `0005` adiciona tipo institucional, vincula tokens ao tenant, ativa RLS para usuários e tokens e registra metadados do algoritmo/chave de assinatura. Não editar migrations aplicadas; evoluir por novas migrations.

## Termos de consentimento e intercorrências (GC-144)

O módulo fica em `app/modules/consents/` e usa quatro tabelas, todas com `hospital_id` e com a policy `tenant_isolation` de RLS (migration `0015`).

| Tabela | O que guarda |
|---|---|
| `consent_terms` | Modelo do termo: título, versão e texto. O mesmo título não pode repetir a versão dentro da instituição. |
| `patient_consents` | Termo assinado por um paciente, com a versão do termo no momento da assinatura, a data e, se houver, o atendimento (`encounter_id`). |
| `consent_signatories` | Quem assinou: paciente, responsável, profissional ou testemunha. Todo consentimento precisa do paciente ou do responsável. |
| `encounter_incidents` | Intercorrência ligada a um atendimento, com gravidade (`low`, `moderate`, `severe`), descrição, conduta e horário. |

Nada é apagado. Termos e intercorrências são desativados (`active = false`) e consentimentos são revogados, com data, autor e motivo. Toda criação, alteração, revogação e desativação gera um evento em `audit_events`. A descrição clínica da intercorrência não é copiada para a auditoria.

Rotas em `/api/v1`: `consent-terms`, `patients/{id}/consents`, `consents/{id}`, `consents/{id}/revoke`, `encounters/{id}/incidents` e `incidents/{id}`.
