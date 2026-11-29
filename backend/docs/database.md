# Modelo de dados atual (GC Intelligence)

Este documento descreve a primeira versão funcional do modelo, trazida dos trabalhos de GC-2, GC-3 e GC-5.

## Entidades implementadas

- `hospitals`: instituição que contrata/usa a plataforma.
- `users`: contas de acesso, com senha derivada e papel RBAC.
- `professionals`: profissionais vinculados a uma instituição e opcionalmente a uma conta.
- `patients`: pacientes vinculados a uma instituição.
- `refresh_tokens`: refresh tokens opacos armazenados apenas como hash.
- `password_reset_tokens`: tokens de recuperação armazenados como hash e uso único.
- `laudo_files`: metadados de arquivos, hash SHA-256 e dados da assinatura técnica.

## Isolamento institucional

A versão existente utiliza `hospital_id` inteiro como FK para `hospitals.id`. Esse identificador é o escopo de tenant da implementação atual. A API resolve o valor a partir do usuário autenticado; o valor enviado no corpo não é confiável. O cabeçalho `X-Hospital-Id` é rejeitado quando diverge do vínculo do usuário.

O PostgreSQL aplica RLS em `patients`, `professionals` e `laudo_files` com `app.current_hospital_id`. A conexão da aplicação não deve usar superuser ou `BYPASSRLS`. O contexto é de sessão nesta versão porque os repositórios fazem commits durante a requisição; a dependência de banco limpa o contexto antes de devolver a conexão ao pool.

## Limitações conhecidas

- O nome `hospitals` é legado e representa a instituição atendida; uma migração futura poderá generalizar formalmente para `organizations` e adicionar tipo (hospital, clínica, laboratório diagnóstico ou veterinário).
- RLS ainda não cobre `users`, `refresh_tokens` e `password_reset_tokens`; esses recursos exigem política específica sem bloquear o fluxo de autenticação.
- O endpoint de resumo financeiro ainda retorna valores demonstrativos, não dados financeiros persistidos.
- A assinatura atual é HMAC de integridade/atribuição, não assinatura digital qualificada ICP-Brasil.
- O storage atual é local em disco; S3-compatible ainda não está conectado.
- Cadastro público é permitido apenas em desenvolvimento; deve permanecer desabilitado em produção até existir fluxo de convite/provisionamento administrativo.

Migrations ficam em `migrations/versions`; não alterar migrations já aplicadas. Criar uma nova migration para cada evolução.
