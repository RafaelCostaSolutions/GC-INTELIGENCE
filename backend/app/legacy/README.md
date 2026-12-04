# Camada de compatibilidade

Este pacote contém a implementação consolidada das branches anteriores de GC-2 a GC-6. Ela foi movida para dentro de `backend/app`, teve os imports ajustados e suas rotas foram conectadas ao router versionado `/api/v1`.

A camada foi mantida temporariamente para preservar o comportamento já desenvolvido e permitir testes de regressão. Não criar novas funcionalidades aqui. Novos recursos devem ser implementados nos módulos de domínio em `app/modules/`, e a migração desta camada para os módulos definitivos deve ocorrer gradualmente, sem duplicar modelos, serviços ou endpoints.

As rotas existentes estão em `server.py`; erros e logs em `errors.py` e `logs.py`; autenticação e RBAC em `auth/`; SQLAlchemy e repositórios em `infra/`; contratos em `schema/`; armazenamento de laudos em `services/`.
