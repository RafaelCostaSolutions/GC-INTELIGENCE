# Arquitetura do frontend — GC Intelligence

Documento baseado no código da branch `refactor/modularizacao` e no backend atualmente versionado em `main`. Para a organização das pastas, consulte [estrutura.md](estrutura.md); para a descrição dos módulos, [modulos.md](modulos.md).

## 1. Visão geral

O frontend é uma SPA React 18 + TypeScript + Vite. O ponto de entrada é `src/main.tsx`; `src/App.tsx` mantém a navegação, o estado transversal e a composição dos setores Clínica e Laboratório. Os módulos de cada setor estão separados em `src/modules/`, com componentes reutilizáveis em `src/components/`.

A navegação interna é controlada por estado, sem roteador de URL nesta versão. Os fluxos principais são:
- Página inicial e busca.
- Resultados e acesso aos setores.
- Visão geral e abas da Clínica.
- Visão geral e abas do Laboratório.

## 2. Estado e dados exibidos

O frontend contém dados de demonstração e valores simulados para painéis, alertas, indicadores e sugestões. As constantes `SEED_*`, `PREDICTIVE_ALERTS`, `GLOBAL_AI` e equivalentes não representam dados obtidos de uma instituição real nem inferência de um modelo de IA em produção.

A interface sinaliza que os dados são fictícios para demonstração. Não utilizar esses valores para decisões assistenciais, faturamento ou gestão real.

## 3. Camada de serviço atual

O único ponto de acesso HTTP compartilhado é `src/services/api.ts`. Na revisão desta PR, o arquivo ainda envia:

```http
POST /actions
Content-Type: application/json

{ "action": "records.list | records.create | records.replace", "args": { ... } }
```

O frontend usa esse contrato para coleções como `gottcured_profile`, `gottcured_alert_state`, `gottcured_patients` e `gottcured_equipe_produtividade`. Vários componentes tratam falhas de persistência e continuam a sessão com estado local ou dados de demonstração. Isso não equivale a persistência confirmada no servidor.

## 4. Contrato do backend atualmente disponível

O backend versionado em `main` monta as rotas de compatibilidade em `/api/v1` por meio de `backend/app/api/v1/router.py` e `backend/app/legacy/server.py`.

| Recurso | Rotas atualmente disponíveis | Autenticação / escopo |
|---|---|---|
| Autenticação | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`, recuperação de senha | JWT Bearer nas rotas protegidas; cadastro público desabilitado em produção |
| Instituições | `GET /hospitals`, `POST /hospitals` | Provisionamento/listagem pública desabilitados em produção |
| Pacientes | `GET/POST /patients`, `GET/PUT/DELETE /patients/{id}` | JWT e tenant derivado do usuário autenticado |
| Profissionais | `GET/POST /professionals`, `GET/PUT/DELETE /professionals/{id}` | JWT e tenant derivado do usuário autenticado |
| Laudos | `POST /laudos/sign`, upload/listagem/consulta/assinatura/verificação de arquivos | JWT e permissões RBAC |
| Financeiro | `GET /finance/summary` | JWT e permissão financeira |

Prefixo completo: `/api/v1`. A documentação OpenAPI fica disponível em `/docs` nos ambientes em que não foi desabilitada.

## 5. Incompatibilidade frontend/backend — bloqueio de integração

**O contrato `POST /actions` chamado pelo frontend não existe no backend atual.** O backend expõe recursos REST tipados, não um repositório genérico de coleções chave-valor.

Há também diferenças de modelo. Por exemplo, o backend de pacientes utiliza campos como `birth_date`, `insurance_card` e `guardian_name`; o estado de demonstração do frontend utiliza propriedades como `birth`, `card` e `guardianRelation`. Além disso, as rotas de pacientes e profissionais exigem JWT e obtêm o tenant a partir do token.

Consequências:
- A chamada atual a `/actions` não persiste os dados nas rotas REST existentes.
- A camada atual não envia Bearer token nem implementa login/renovação de sessão.
- As coleções de perfil, estado dos alertas e produtividade não possuem equivalentes REST correspondentes no backend publicado.
- Não é correto redirecionar essas operações para pacientes/profissionais, nem criar um fallback que simule sucesso.

### Decisão técnica necessária

A integração deve ser feita por recursos REST tipados e contratos explícitos. Para concluir:
1. Definir o fluxo de autenticação da interface, incluindo login, armazenamento seguro/renovação de sessão e logout.
2. Implementar um cliente HTTP configurável por ambiente, com Bearer token, tratamento padronizado de erros e timeout.
3. Mapear e validar DTOs do frontend para os schemas Pydantic, incluindo datas, identificadores e campos opcionais.
4. Migrar os fluxos de pacientes e profissionais para os endpoints existentes, com testes autenticados de leitura/criação/edição e isolamento por tenant.
5. Definir endpoints e persistência para as coleções ainda sem recurso equivalente (perfil, alertas, produtividade e demais domínios), ou retirar explicitamente essas operações do escopo integrado.
6. Não considerar dados de demonstração como registros persistidos; distinguir visualmente dados locais/simulados de dados retornados pela API.

Até essas etapas serem implementadas, a integração funcional frontend/backend permanece **pendente**. A PR de modularização não deve declarar que essa integração foi concluída.

## 6. Regras de negócio e funcionalidades simuladas

- As sugestões e previsões exibidas em painéis são dados fixos e regras demonstrativas, não chamadas a um serviço de IA.
- Há regras locais para validação e apresentação em alguns módulos, mas isso não substitui validação no backend.
- A exportação CSV gera arquivo CSV. A função denominada `downloadSimulatedPdf` produz texto simples e não um PDF válido.
- Os dados de exemplo devem permanecer claramente identificados como demonstração.

## 7. Validação funcional automatizada

O CI executa testes de navegador com Playwright/Chromium para verificar:
- Carregamento da página inicial e identificação dos dados demonstrativos.
- Navegação da página inicial para Clínica e abertura do Cadastro de Pacientes.
- Navegação para Laboratório e abertura de Pedidos e Exames.

Esses testes são smoke tests dos principais caminhos de navegação. Eles não cobrem todas as abas, regras clínicas, persistência autenticada, permissões ou integração real com a API. A cobertura deve ser ampliada conforme os contratos REST forem integrados.

## 8. Segurança e condições para dados reais

Antes de conectar dados reais:
- Implementar autenticação e controle de sessão na interface.
- Validar RBAC e isolamento multi-tenant no backend em todas as operações.
- Configurar CORS por ambiente e HTTPS.
- Não armazenar segredos no frontend.
- Validar LGPD, auditoria, retenção, consentimento e controle de acesso.
- Testar falhas de rede, expiração de token e respostas 401/403/404/409/422/5xx.

## 9. Limites desta PR

Esta PR entrega a modularização do frontend e adiciona validação automatizada de navegação. Ela não entrega, por si só, autenticação visual, persistência real das coleções, migração de contratos ou integração funcional com o backend. Esses itens precisam de implementação e revisão próprias antes de qualquer uso operacional.
