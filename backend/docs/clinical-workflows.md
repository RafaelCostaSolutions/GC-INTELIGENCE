# Fluxos clínicos — GC Intelligence

Todas as rotas estão sob `/api/v1`. O tenant é derivado do JWT e as tabelas clínicas usam PostgreSQL RLS. Perfis e permissões são explicitados por endpoint; conteúdo clínico não deve ser enviado a logs ou metadados de auditoria.

## Pacientes (BE-10)

- `GET /patients?q=<nome-ou-fragmento>`: busca por nome ou CPF.
- `GET /patients?cpf=<11-dígitos>`: busca exata por CPF, armazenado sem pontuação.
- `POST /patients`, `GET /patients/{id}`, `PUT /patients/{id}`, `DELETE /patients/{id}`: CRUD já existente; exclusão é desativação lógica.
- CPF deve conter 11 dígitos quando informado e é único por instituição.

## Profissionais, especialidades e vínculos (BE-12)

- CRUD de profissionais permanece em `/professionals`.
- `GET/POST /specialties`, `PATCH/DELETE /specialties/{id}`.
- `POST /professionals/{id}/specialties`, `GET /professionals/{id}/specialties`.
- `POST/GET /professionals/{id}/links`, `DELETE /professional-links/{id}`.
- Especialidades e vínculos são tenant-scoped; desativação preserva histórico.

## Agenda, salas e atendimento (BE-13/14)

- `GET/POST /rooms`.
- `GET/POST /appointments`, `PATCH /appointments/{id}`, `POST /appointments/{id}/cancel`.
- Ciclo de atendimento: `scheduled -> checked_in -> in_progress -> completed`.
- Check-in: `POST /appointments/{id}/check-in`; iniciar: `POST /appointments/{id}/start`; concluir: `POST /appointments/{id}/complete`.
- Retornos usam `return_for_id`; horários conflitantes para o mesmo profissional ou sala retornam HTTP 409.
- O bloqueio de conflito é verificado na API; concorrência extrema ainda requer constraint/lock transacional adicional no banco antes de uso em produção.

## Busca global (BE-15)

`GET /search?q=<termo>` retorna resultados separados por pacientes, profissionais, consultas e equipamentos. O endpoint não pesquisa conteúdo de prontuários nem texto de evolução clínica.

## Prontuário (BE-11)

- `POST /encounters` cria atendimento clínico.
- `POST /encounters/{id}/notes` registra anamnese ou evolução.
- `GET /patients/{id}/clinical-history` recupera atendimentos e notas em ordem cronológica.
- Notas são append-only pela API; após fechar o atendimento, não é permitido inserir novas notas.
- Acesso é restrito a perfis clínicos autorizados. Revisão de consentimento, retenção, trilha de acesso e política de prontuário devem preceder produção.

## Prescrição e segurança medicamentosa (GC-20/21/22/23/25)

- `POST /prescriptions`, `GET /prescriptions/{id}`, `PATCH /prescriptions/{id}`.
- Modelos/favoritos: `POST/GET /prescription-templates`.
- Alergias: `POST/GET /patients/{id}/allergies`.
- Regras locais de interação: `POST /medication-interaction-rules`; devem ser revisadas por profissional habilitado e conter referência de fonte.
- A API alerta sobre duplicidade de princípio ativo na mesma prescrição ou em prescrições assinadas anteriores, alergias cadastradas por correspondência exata de princípio ativo e interações presentes nas regras locais habilitadas.
- Alertas críticos precisam ser reconhecidos antes da assinatura.
- Assinatura: `POST /prescriptions/{id}/sign`; verificação: `GET /prescriptions/{id}/verify`.
- Prescrição assinada é bloqueada na API e por trigger PostgreSQL contra UPDATE/DELETE. Revogação formal de receita assinada exige fluxo próprio, ainda não incluído.
- Receitas `controlled` e `special` recebem identificador interno sequencial baseado no ID do registro. Ele não substitui numeração oficial, talonário, autorização sanitária ou regras específicas de receituário controlado.

**Limites clínicos importantes:** o mecanismo de interação é uma base local administrada pela instituição, não uma base farmacológica nacional/comercial completa. Correspondência textual exata não substitui normalização de sais, marcas, classes, dose, função renal/hepática ou revisão farmacêutica. Não usar como suporte autônomo à decisão clínica.

## Solicitações de exames (GC-24)

- `POST/GET /exam-orders`.
- `PATCH /exam-orders/{id}/status?status=accepted|collected|completed|cancelled`.
- A clínica registra instituição de destino; o laboratório destinatário pode visualizar e atualizar a solicitação pela política RLS específica.
- A API mantém a solicitação e seu ciclo de status; integração HL7/FHIR/LIS depende do contrato e endpoint do laboratório.

## WhatsApp (GC-26)

- Registrar autorização: `PUT /patients/{id}/communication-consent/whatsapp`.
- Enfileirar aviso de prescrição assinada: `POST /prescriptions/{id}/send-whatsapp`.
- Enfileirar aviso de pedido de exame: `POST /exam-orders/{id}/send-whatsapp`.
- Configure `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_API_VERSION` e `FRONTEND_BASE_URL`.
- A mensagem é uma notificação genérica para consultar o documento no portal, não anexa dados clínicos ao WhatsApp. A tela/rota autenticada do portal do paciente deve existir no frontend.
- Sem consentimento registrado ou credenciais válidas, o endpoint não envia. Delivery status é armazenado sem conteúdo clínico nem número completo.

## Segurança, implantação e validação

A migration é `0010_clinical_workflows`. Depois do merge:
```bash
docker compose --profile tools run --rm migrate
```
O trigger de imutabilidade e as políticas RLS são criados apenas no PostgreSQL; SQLite serve aos testes locais. Configure `SIGNING_KEY` em ambiente seguro. HMAC-SHA256 é uma assinatura técnica de integridade/atribuição, não assinatura ICP-Brasil nem certificado digital qualificado. Validar LGPD, CFM/Conselhos profissionais, regras sanitárias e requisitos de assinatura aplicáveis antes de operar com dados reais.
