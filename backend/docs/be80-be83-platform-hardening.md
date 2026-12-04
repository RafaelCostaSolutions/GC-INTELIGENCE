# BE-80 a BE-83 — confiabilidade e preparação para produção

Esta entrega fornece ferramentas e controles iniciais. Não representa certificação, teste de produção, backup externo configurado ou migração executada em dados reais.

## BE-80 — carga e desempenho
- Execute `k6 run backend/performance/k6_search_load.js` com `BASE_URL`, `ACCESS_TOKEN` e `HOSPITAL_ID` de uma instituição de teste.
- Perfil padrão: 500 usuários virtuais por 3 minutos.
- Critérios: p95 da busca global abaixo de 500 ms e taxa de falhas abaixo de 1%.
- Execute apenas em staging isolado; nunca contra produção sem janela, aprovação e limites definidos.
- O relatório de cada execução deve registrar commit, ambiente, dataset sintético, VUs, duração, p50/p95/p99, taxa de erro, CPU, memória, conexões PostgreSQL/Redis e gargalos.

## BE-81 — backup e restauração
- O script `scripts/backup_postgres.sh` cria dump custom do PostgreSQL, cifra com age e calcula SHA-256.
- Configure `DATABASE_URL`, `BACKUP_DIR`, `BACKUP_RETENTION_DAYS` e `BACKUP_AGE_RECIPIENT`.
- O agendador (cron/Kubernetes Job/serviço gerenciado) e o envio para storage externo imutável precisam ser configurados no ambiente.
- O script `scripts/restore_verify_postgres.sh` exige banco de verificação isolado e chave privada age; restauração nunca deve apontar para produção.
- RPO/RTO iniciais propostos para validação: RPO 24 h e RTO 8 h. O responsável técnico/negócio deve aprovar metas definitivas após medir restaurações.
- Faça teste de restauração mensal e após mudança relevante de schema. Preserve logs de execução, checksum, duração e resultado de smoke tests.

## BE-82 — segurança de borda
- `EdgeSecurityMiddleware` aplica limite fixo por IP/método/rota com Redis e headers de segurança.
- Em produção, falha do Redis resulta em 503 (fail closed); configure Redis altamente disponível e monitore a métrica/erro.
- Não confie diretamente em `X-Forwarded-For`; o proxy confiável deve normalizar o IP antes de encaminhar a requisição.
- TLS, WAF, proteção DDoS, rotação de certificados, criptografia de volumes, KMS e políticas de chaves são responsabilidades da infraestrutura. Não habilite tráfego externo sem essas camadas.
- Criptografia de backup é feita com age; não substitui criptografia de volume/banco e gestão de chaves.

## BE-83 — migração de legado
- `scripts/validate_legacy_csv.py` é um preflight não destrutivo: exige `source_id`, `hospital_id`, `record_type`, valida IDs e detecta duplicidades.
- O relatório não imprime valores clínicos nem PII.
- Antes de importar: documente mapeamento origem/destino, regras de normalização, política de duplicidade, retenção, consentimento/base legal, reconciliação de contagens e plano de rollback.
- Execute primeiro em staging com cópia minimizada/pseudonimizada. A migração final deve ser idempotente, transacional por lote e auditada.
- A validação amostral deve ser assinada pelo responsável da instituição. Não existe carga automática de dados reais nesta entrega.

## Limites e evidências pendentes
- Nenhum teste de carga foi executado contra ambiente do cliente nesta entrega.
- Nenhum backup foi agendado nem enviado para storage externo.
- Nenhuma restauração real foi executada.
- WAF/TLS/KMS e criptografia em repouso dependem do provedor e da infraestrutura implantada.
- Nenhum dado legado foi importado.
