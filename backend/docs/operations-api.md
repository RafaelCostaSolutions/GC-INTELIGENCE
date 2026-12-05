# APIs operacionais — GC Intelligence

Todas as rotas abaixo estão sob `/api/v1`, exigem JWT e derivam o tenant do usuário autenticado. O cliente não define `hospital_id`; PostgreSQL RLS aplica o mesmo escopo no banco. Os endpoints de gestão exigem perfil `admin` ou `gestor`.

## Equipamentos (GC-05)

| Método | Rota | Uso |
|---|---|---|
| GET | `/equipment` | Lista com filtros `status`, `category`, `include_inactive`, paginação |
| POST | `/equipment` | Cadastra patrimônio |
| GET | `/equipment/{id}` | Consulta equipamento do tenant |
| PATCH | `/equipment/{id}` | Atualiza dados ou desativa logicamente |

Campos de cadastro: `asset_tag`, `name`, `category`; fabricante, modelo, série, localização, situação, criticidade, datas de aquisição/garantia e observações são opcionais. O patrimônio é único dentro de cada instituição.

## Manutenção (GC-08)

| Método | Rota | Uso |
|---|---|---|
| GET | `/maintenance` | Lista por status, equipamento e data limite |
| POST | `/maintenance` | Agenda manutenção preventiva ou corretiva |
| PATCH | `/maintenance/{id}` | Atualiza agenda, fornecedor, custo e status |

Ao mudar o status para `completed`, a API registra `completed_at`. O equipamento informado precisa pertencer ao mesmo tenant. O primeiro incremento implementa ocorrências individuais, sem recorrência automática.

## Alertas (GC-09)

| Método | Rota | Uso |
|---|---|---|
| GET | `/alerts` | Lista por status e severidade |
| POST | `/alerts` | Registra alerta operacional |
| POST | `/alerts/{id}/acknowledge` | Reconhece alerta |
| POST | `/alerts/{id}/resolve` | Resolve alerta |

Severidades: `info`, `warning`, `critical`. Status: `open`, `acknowledged`, `resolved`. A API fornece o ciclo de vida; geração automática, notificações e escalonamento precisam ser configurados em uma etapa posterior.

## Indicadores (GC-10)

`GET /indicators/summary?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD`

Retorna totais de equipamentos ativos/em manutenção, manutenções vencidas ou devidas, alertas abertos/críticos e valores financeiros pagos no período. O endpoint retorna indicadores descritivos agregados, não previsões nem recomendações clínicas.

## Segurança e auditoria

- Cada consulta e escrita é limitada por `hospital_id` autenticado.
- As tabelas `equipment`, `preventive_maintenance` e `operational_alerts` têm RLS forçada no PostgreSQL.
- As mutações relevantes geram eventos na trilha de auditoria.
- Os filtros de paginação têm limites máximos; não use mensagens de alerta para inserir dados clínicos identificáveis sem política de retenção e acesso definida.
