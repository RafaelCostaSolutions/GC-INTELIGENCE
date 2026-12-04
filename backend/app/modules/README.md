# Domain modules

Each business capability belongs in its own package (for example, identity, organizations, patients, scheduling, inventory, pharmacy, finance, laboratory, reports and audit).

A module may contain:
- router.py: HTTP routes only;
- schemas.py: request/response contracts;
- models.py: SQLAlchemy entities owned by the domain;
- service.py: business rules and use-case orchestration;
- repository.py: persistence queries.

Create only the files and layers that the use case needs. Keep dependencies between modules explicit and avoid cross-domain database access through another module's internal repository. Shared infrastructure belongs in app/core or app/db.
