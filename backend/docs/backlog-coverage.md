# Backlog coverage — backend

| Item | Estado nesta entrega | Evidência principal |
|---|---|---|
| BE-05 | Complementado | Tenant JWT, RLS nas novas tabelas e teste de catálogo RLS |
| BE-06 | Base existente mantida | Logs JSON, request ID, métricas, health checks e handlers padronizados |
| BE-07 | Base existente mantida | Upload validado, SHA-256, assinatura HMAC e testes de integridade |
| GC-05 | Implementado | API de equipamentos e patrimônio único por tenant |
| GC-08 | Implementado (primeira versão) | Agenda e ciclo de vida de manutenção |
| GC-09 | Implementado (primeira versão) | API de alertas, reconhecimento e resolução |
| GC-10 | Implementado (primeira versão) | Resumo de indicadores operacionais e financeiros |
| GC-15 | Ampliado | Testes de fluxo, isolamento e documentação de endpoints |

Os estados "primeira versão" representam a base funcional de API, não automação de processos, integração com fornecedores ou regras de negócio ainda não especificadas.


## Núcleo operacional de laboratório — PR #10

| Item | História Jira | Estado técnico nesta branch | Evidência / limite |
|---|---|---|---|
| BE-40 | GC-146 | Implementado na primeira versão | Catálogo, áreas, preparo, referências, filtros e histórico de versões; revisar conteúdo técnico com responsável do laboratório |
| BE-41 | GC-147 | Implementado na primeira versão | Convênios, preços por vigência, pacotes e preço de pacote; validar regras comerciais e casos de vigência sobreposta |
| BE-42 | GC-148 | Implementado na primeira versão | Encaminhamento persistente, fila lógica, confirmação e retorno; transmissão externa depende de adaptador/worker |
| BE-43 | GC-149 | Implementado na primeira versão | Pedido digital, exames/pacotes e fila por prioridade; validar todas as regras de negócio do solicitante |
| BE-44 | GC-150 | Implementado como interface de integração | Histórico e simulação; elegibilidade real/TISS indisponível até integração e homologação com operadora |
| BE-45 | GC-151 | Implementado na primeira versão | Agendar, remarcar, cancelar e histórico append-only; aprofundar testes de concorrência de agenda |
| BE-46 | GC-152 | Implementado na primeira versão | Código de barras, eventos e payload ZPL; impressão física depende de frontend/dispositivo |
| BE-47 | GC-153 | Implementado na primeira versão | Recebimento, transporte, recoleta e descarte controlado; validar retenção e descarte com responsável técnico |

A validação automatizada da cabeça da branch da PR #10 em 30/11/2026 concluiu com sucesso: migrations PostgreSQL, Ruff, mypy e 63 testes de backend aprovados (1 aviso de depreciação). Isso comprova a execução do pipeline, não homologação de integrações externas nem implantação em produção.

A situação de integração das PRs e a estratégia necessária para incorporar as branches estão registradas em [project-overview.md](project-overview.md).
