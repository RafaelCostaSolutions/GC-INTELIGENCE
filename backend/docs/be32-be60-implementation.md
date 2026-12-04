# BE-32 a BE-60 — Extensões de Clínica e Laboratório

**Branch:** `feature/be32-be60-clinic-lab-extensions`  
**Base:** `feature/GC-144-consents-incidents`  
**Migration:** `0016_clinic_lab_extensions.py`

Esta entrega acrescenta persistência multi-tenant e endpoints para as histórias indicadas. Todas as tabelas novas possuem `hospital_id`; a migration habilita e força PostgreSQL RLS. As rotas exigem autenticação e perfil apropriado e registram auditoria nas operações de escrita sensíveis.

## Cobertura por história

| História | Entrega nesta branch | Rotas principais |
|---|---|---|
| BE-32 | Metas terapêuticas e histórico de vacinação | `/clinic/therapeutic-goals`, `/clinic/vaccinations` |
| BE-33 | Reserva de procedimento com conflito de sala, profissional e equipamento | `/clinic/procedures` |
| BE-34 | Lotes/ciclos de esterilização e registro de limpeza | `/clinic/sterilization/batches`, `/clinic/cleaning-records` |
| BE-35 | Termos, consentimentos e intercorrências já implementados na PR #11 | `/consent-terms`, `/patients/{id}/consents`, `/encounters/{id}/incidents` |
| BE-36 | Escalas sem sobreposição e cálculo auditável de repasse fixo, percentual ou por consulta | `/clinic/professional-shifts`, `/clinic/professional-payouts` |
| BE-48 | Associação de resultado laboratorial a leito/unidade | `/lab/results/{id}/inpatient-link`, `/lab/inpatient-results` |
| BE-50 | Registro, validação em duas etapas para resultado crítico e consulta de histórico | `/lab/results`, `/lab/results/{id}/validate`, `/lab/results/{id}/history` |
| BE-51 | Versões imutáveis de laudo, digest de integridade e segunda via identificada | `/lab/results/{id}/reports` |
| BE-52 | Registro de entrega por portal, WhatsApp, e-mail ou impressão | `/lab/results/{id}/deliveries` |
| BE-53 | Controle analítico e bloqueio do lote quando o controle falha | `/lab/quality-controls`, `/lab/quality-controls/{id}/review` |
| BE-54 | Lançamentos rastreáveis e margem por exame/período | `/finance/lab/entries`, `/finance/lab/margins` |
| BE-55 | Glosas, acompanhamento de recurso e contas a receber/vencidas | `/finance/clinic/claims`, `/finance/clinic/receivables` |
| BE-56 | Cadastro de insumos/reagentes, lotes e movimentações com bloqueio por vencimento, recall ou retenção de qualidade | `/inventory/items`, `/inventory/movements`, `/inventory/recipes` |
| BE-57 | Divergência entre consumo esperado por receita de exame e saídas registradas | `/inventory/discrepancies/detect` |
| BE-60 | Modo IA com sugestões gerenciais baseadas em evidências operacionais e indicação de incerteza | `POST /ai/clinica/suggest` |

## Limites deliberados e validações de negócio

- O Modo IA desta primeira entrega é **assistência baseada em regras explicáveis**. Não é modelo preditivo treinado, não deve ser apresentado como previsão estatística e não executa ações automaticamente.
- O registro de entrega cria uma solicitação/fila interna. Envio real por WhatsApp/e-mail exige adaptadores, credenciais, consentimento comprovado no fluxo de integração e retorno do provedor. Impressão física depende do frontend/dispositivo.
- O hash do laudo comprova integridade do conteúdo dentro do serviço; não equivale a assinatura ICP-Brasil nem substitui validação jurídica/regulatória.
- A comparação histórica expõe resultados anteriores para avaliação profissional; não interpreta nem altera resultado clínico automaticamente.
- Resultado crítico exige validação por dois usuários diferentes antes da liberação.
- Controle de qualidade reprovado mantém o lote bloqueado. A liberação exige controle aprovado após ação corretiva e revisão gerencial.
- Detecção de consumo sem registro apenas gera divergências para revisão; nunca realiza baixa automática.
- Financeiro calcula indicadores a partir dos lançamentos registrados nesta frente; não substitui conciliação contábil, faturamento fiscal ou integração homologada com convênios.
- Regras clínicas, esterilização, validade, retenção, critérios de liberação e metas precisam de validação do responsável técnico de cada instituição.

## Testes

Foram adicionados testes de aceitação para metas/vacinação, bloqueio de lote após controle reprovado e comportamento não-autônomo do Modo IA em `tests/test_clinic_lab_extensions.py`.

Antes de considerar a entrega concluída:
1. Executar migrations PostgreSQL e validar RLS com role de runtime sem BYPASSRLS.
2. Executar `ruff check app tests migrations`, `mypy app` e `python -m pytest -v`.
3. Completar testes de conflito concorrente de sala/equipamento, dupla validação, autorização de entrega e cálculos financeiros.
4. Homologar adaptadores externos e fluxos de ponta a ponta com frontend.

**Estado:** código e testes adicionados à branch; aguardando CI, revisão e integração. Não houve merge nem deploy.
