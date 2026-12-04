# BE-61 a BE-67 — inteligência e relatórios

## APIs implementadas

- `POST /api/v1/ai/laboratorio/suggest`: regras explicáveis para estoque, manutenção, fila e controle de qualidade; sem execução automática.
- `GET /api/v1/ai/pre-consulta/{patient_id}`: resumo estruturado de notas, alergias e resultados, com fonte e data; acesso clínico e auditoria.
- `POST /api/v1/ai/pre-consulta/{patient_id}/feedback`: registra aceitação/ignorar pelo profissional.
- `GET /api/v1/ai/predictions`: baseline histórico de faltas e tendência de demanda laboratorial; informa amostra e limitações.
- `POST /api/v1/ai/scenarios/simulate`: simulação determinística de volume, receita, custo e margem com premissas explícitas, sem alterar o razão operacional.
- `GET /api/v1/management/efficiency`: nota 0–100 e cobertura de dados.
- `GET /api/v1/management/monthly-summary?year=YYYY&month=MM`: resumo mensal sob demanda.
- `GET /api/v1/dashboards/sector?sector=clinic|laboratory&date_from=YYYY-MM-DD&date_to=YYYY-MM-DD`: tendências, mapa de calor por dia/hora e distribuição de status; exportação JSON, CSV, XLSX ou PDF.
- `GET /api/v1/reports/annual?year=YYYY&export=json|csv|pdf`: relatório anual consolidado.

## Fórmula do indicador de eficiência

A nota usa os componentes disponíveis e renormaliza os pesos quando uma fonte não tem dados:

| Componente | Peso |
|---|---:|
| Atendimentos concluídos / agendados | 35% |
| Pedidos laboratoriais concluídos / recebidos | 30% |
| Equipamentos ativos / equipamentos cadastrados | 20% |
| Margem direta laboratorial / receita laboratorial | 15% |

A nota é nula quando não há nenhuma fonte. A resposta informa cobertura e tamanho das amostras; a fórmula é operacional e precisa de aprovação dos gestores antes de ser usada para avaliação institucional ou remuneração.

## Limites de IA e segurança clínica

- As sugestões laboratoriais são regras determinísticas e explicáveis, não modelo treinado.
- O resumo pré-consulta apenas organiza dados já registrados; não diagnostica nem prescreve.
- A previsão de faltas é uma taxa histórica institucional. A tendência de demanda compara janelas consecutivas. Não há modelo validado para agravamento clínico; a API retorna essa previsão como indisponível.
- Métricas de calibração/acurácia não são reportadas como validadas; a resposta marca `baseline_only` e `not_measured`.
- Simulações são cenários matemáticos condicionados às premissas do gestor, não previsões garantidas.
- Relatórios e dashboards são agregados por tenant; o resumo pré-consulta é individual e restrito a perfis clínicos, com trilha de auditoria.

## Automatização e homologação pendentes

O resumo mensal e o relatório anual são gerados por chamada autenticada; o agendamento automático mensal depende de um scheduler operacional. A validação de fórmulas, pesos e critérios clínicos precisa dos responsáveis técnicos e gestores da instituição.
