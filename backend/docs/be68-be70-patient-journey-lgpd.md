# BE-68 a BE-70 — jornada laboratorial, integração e LGPD

## BE-68 — jornada WhatsApp do laboratório

A API `POST /api/v1/lab/patient-journey/messages` registra eventos de:
- solicitação de agendamento;
- lembrete e confirmação;
- atualização de fila;
- resultado disponível;
- necessidade de recoleta;
- pesquisa de satisfação.

O envio usa mensagens genéricas, sem incluir laudos, resultados, diagnósticos ou outros dados clínicos. Antes de enviar, exige:
1. consentimento de comunicação por WhatsApp já registrado em `communication_consents`;
2. consentimento específico para a finalidade `lab_patient_communications` em `data_processing_consents`;
3. telefone cadastrado e credenciais da WhatsApp Cloud API.

O worker verifica novamente os consentimentos antes de transmitir, para respeitar revogações ocorridas após o enfileiramento. O status é registrado como queued/sent/failed. Transferência humana preserva contexto em `POST /api/v1/lab/patient-journey/{id}/handoff`; opt-out revoga os consentimentos relacionados em `POST /api/v1/lab/patient-journey/{id}/opt-out`.

**Limites:** webhook autenticado de status delivered/read, automações de agendamento e integração com atendimento humano/CRM ainda dependem de configuração e contrato do provedor. A API não envia conteúdo clínico via WhatsApp.

## BE-69 — integração Clínica-Laboratório e manutenção

- `POST /api/v1/maintenance/{maintenance_id}/impacts` registra setor afetado, serviço, atraso estimado e vínculo opcional com pedido laboratorial ou agendamento clínico.
- `GET /api/v1/clinic-lab/maintenance-impacts` consulta impactos por setor/status.
- `PATCH /api/v1/maintenance-impacts/{impact_id}` registra mitigação/encerramento.

O vínculo é tenant-scoped e auditado. A estimativa é declarada pelo gestor; o sistema não altera automaticamente horários, filas, SLA ou prazos clínicos.

## BE-70 — LGPD

- Cadastro de atividades de tratamento com finalidade, base legal, categorias e retenção.
- Consentimento por paciente/finalidade/versão, com histórico e revogação.
- Solicitações de titulares: acesso, correção, eliminação, portabilidade, oposição e informação.
- Trilha específica de finalidade/base legal/ação, além da auditoria geral.
- Solicitações de eliminação exigem revisão jurídica e análise de retenção; não há exclusão automática de prontuários.

Endpoints:
- `POST/GET/PATCH /api/v1/privacy/processing-activities`
- `POST/GET /api/v1/privacy/patients/{patient_id}/consents`
- `POST /api/v1/privacy/consents/{consent_id}/revoke`
- `POST/GET /api/v1/privacy/data-subject-requests`
- `PATCH /api/v1/privacy/data-subject-requests/{request_id}`
- `GET /api/v1/privacy/processing-events`

A API não determina automaticamente a base legal correta: o controlador deve cadastrar e validar finalidade, hipótese legal, retenção, transparência, identidade do titular e exceções legais com seu encarregado/jurídico. O prazo inicial de 15 dias é SLA operacional configurado no registro, não declaração de prazo universal para toda hipótese da LGPD.

## Migração

Migration Alembic `0017_privacy_messaging` cria as tabelas tenant-scoped com RLS no PostgreSQL. Execute em ambiente de teste e valide isolamento com a role de runtime `gc_app` antes de promover.
