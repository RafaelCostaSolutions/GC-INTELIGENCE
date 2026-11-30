# Integrações do módulo laboratorial

## Princípio

Os contratos tipados para os adaptadores estão em `app/modules/lab_adapter_contracts.py`: `InsurerEligibilityAdapter`, `SupportLaboratoryAdapter` e `LabelPrinterAdapter`. Eles definem os payloads internos e as respostas normalizadas sem acoplar o domínio a um fornecedor. Nenhum adaptador de rede concreto é incluído nesta entrega.

O módulo funciona sem credenciais ou conexões externas. Os fluxos são persistidos no banco e expõem pontos de extensão para adaptadores. Enquanto um adaptador real não for instalado e validado, o GC não envia dados para operadoras ou laboratórios e não deve apresentar uma operação como transmissão concluída.

## Convênios, pacotes e elegibilidade

- `POST /api/v1/lab/panel-prices`: cadastra preço de pacote por convênio e período de vigência. Ao criar pedido com um pacote, o sistema utiliza o preço do pacote quando houver preço vigente; caso contrário, calcula pelos preços individuais dos exames.
- Os pedidos preservam os IDs dos pacotes solicitados, além dos exames expandidos.

- `POST /api/v1/lab/orders/{order_id}/authorization-checks`: registra uma consulta de elegibilidade/autorização. O modo atual aceita apenas simulação (`simulated=true)); `simulated=false` retorna HTTP 501 até existir adaptador de operadora.
- `GET /api/v1/lab/orders/{order_id}/authorization-checks`: histórico das verificações.
- `PUT /api/v1/lab/integrations/config`: registra o tipo de adaptador, estado e referência de segredo no cofre. A integração não pode ser habilitada antes da implementação do adaptador.
- Não armazenar tokens, senhas, chaves privadas ou API keys em `settings_json`. Armazenar o segredo em um cofre externo e informar somente `secret_reference`.

Pedidos vinculados a convênio iniciam com autorização pendente e não podem ser agendados até que a autorização seja registrada como autorizada ou não exigida. O adaptador futuro deverá traduzir o contrato interno para o padrão exigido pela operadora (por exemplo, TISS), normalizar a resposta e registrar protocolo, horário, status e metadados sanitizados.

## Laboratórios de apoio

- `POST /api/v1/lab/orders/{order_id}/support-referrals`: cria encaminhamento persistente e associa pedido, laboratório e adaptador.
- `POST /api/v1/lab/support-referrals/{referral_id}/dispatch`: coloca o encaminhamento na fila lógica. A implementação atual não faz chamada de rede; retorna `external_call_performed=false`.
- `POST /api/v1/lab/support-referrals/{referral_id}/confirm-dispatch`: registra a confirmação e a data de envio após o adaptador/worker externo concluir a transmissão.
- `GET /api/v1/lab/orders/{order_id}/support-referrals`: lista os encaminhamentos vinculados ao pedido.
- `POST /api/v1/lab/support-referrals/{referral_id}/result`: registra retorno e referência do resultado.
- Os endpoints legados `/lab/orders/{id}/send-to-support` e `/lab/orders/{id}/support-result` retornam HTTP 409 para direcionar o uso do fluxo persistente.
- Cada encaminhamento mantém status, referência externa, datas de envio/retorno e metadados da solicitação/resposta.

O adaptador real poderá ser implementado para API REST, HL7 ou FHIR conforme o contrato do laboratório de destino. Não assumir que todo laboratório oferece os mesmos formatos.

## Agenda de coleta

- `GET /api/v1/lab/appointments/{appointment_id}/history`: retorna eventos imutáveis de agendamento, remarcação e cancelamento, com horários anterior/novo, motivo, responsável e data.

## Etiquetas

- `GET /api/v1/lab/specimens/{specimen_id}/label`: gera payload ZPL com código de barras e tipo de amostra.
- A resposta contém `physical_print_performed=false`. A impressão física exige integração do frontend/dispositivo com impressora compatível.

## Rastreabilidade e descarte

- `PUT /api/v1/lab/specimen-policies/{specimen_type}`: configura retenção mínima em horas por tipo de amostra e se exige autorização gerencial.
- `POST /api/v1/lab/specimens/{specimen_id}/disposal-approval`: registra autorização de descarte.
- `POST /api/v1/lab/specimens/{specimen_id}/controlled-disposal`: valida retenção e autorização antes de descartar.
- Sem política cadastrada, aplica-se retenção conservadora padrão de 24 horas.

A política final de retenção e descarte deve ser validada pelo responsável técnico e pela regulamentação aplicável ao estabelecimento.

## Versionamento do catálogo

- Alterações em referências ou preparo do exame preservam automaticamente a definição anterior.
- `GET /api/v1/lab/exams/{exam_id}/versions` consulta o histórico por tenant.

Falhas de tentativa de integração com operadora são persistidas no histórico de autorização e auditadas, mesmo quando a resposta ao cliente é HTTP 501 por falta de adaptador real.

## Segurança

Todas as tabelas novas possuem `hospital_id` e RLS no PostgreSQL. Credenciais não são armazenadas no banco de configurações; somente referências a um cofre de segredos. Auditoria registra mudanças de estado e metadados operacionais, evitando registrar conteúdo clínico ou credenciais desnecessárias.
