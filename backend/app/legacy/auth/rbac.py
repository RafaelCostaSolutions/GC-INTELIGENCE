"""Role-Based Access Control with tenant-scoped permission overrides."""
from enum import Enum
from typing import Callable, Set

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.tenant import set_tenant_context
from app.legacy.auth.deps import get_current_user
from app.legacy.errors import ApiError
from app.legacy.infra.sqlalchemy.models.models import User
from app.modules.models import RolePermissionGrant


class Role(str, Enum):
    ADMIN = "admin"
    GESTOR = "gestor"
    MEDICO = "medico"
    ENFERMEIRO = "enfermeiro"
    RECEPCIONISTA = "recepcionista"
    TECNICO_LAB = "tecnico_lab"


ALL_ROLES: Set[str] = {r.value for r in Role}


class Permission(str, Enum):
    FINANCE_READ = "finance:read"
    FINANCE_WRITE = "finance:write"
    LAUDO_READ = "laudo:read"
    LAUDO_SIGN = "laudo:sign"
    LAB_READ = "lab:read"
    LAB_WRITE = "lab:write"
    PATIENTS_READ = "patients:read"
    PATIENTS_WRITE = "patients:write"
    PROFESSIONALS_READ = "professionals:read"
    PROFESSIONALS_WRITE = "professionals:write"
    USERS_MANAGE = "users:manage"
    REPORTS_READ = "reports:read"
    AUDIT_READ = "audit:read"
    INTEGRATIONS_MANAGE = "integrations:manage"


ROLE_PERMISSIONS: dict[str, Set[str]] = {
    Role.ADMIN: {p.value for p in Permission},
    Role.GESTOR: {
        Permission.FINANCE_READ.value, Permission.FINANCE_WRITE.value,
        Permission.LAUDO_READ.value, Permission.LAB_READ.value, Permission.LAB_WRITE.value,
        Permission.PATIENTS_READ.value, Permission.PATIENTS_WRITE.value,
        Permission.PROFESSIONALS_READ.value, Permission.PROFESSIONALS_WRITE.value,
        Permission.USERS_MANAGE.value, Permission.REPORTS_READ.value, Permission.AUDIT_READ.value,
    },
    Role.MEDICO: {
        Permission.LAUDO_READ.value, Permission.LAUDO_SIGN.value, Permission.LAB_READ.value,
        Permission.LAB_WRITE.value, Permission.PATIENTS_READ.value, Permission.PATIENTS_WRITE.value,
        Permission.PROFESSIONALS_READ.value, Permission.REPORTS_READ.value,
    },
    Role.ENFERMEIRO: {
        Permission.LAUDO_READ.value, Permission.LAB_READ.value, Permission.PATIENTS_READ.value,
        Permission.PATIENTS_WRITE.value, Permission.PROFESSIONALS_READ.value, Permission.REPORTS_READ.value,
    },
    Role.RECEPCIONISTA: {
        Permission.LAUDO_READ.value, Permission.PATIENTS_READ.value, Permission.PATIENTS_WRITE.value,
        Permission.PROFESSIONALS_READ.value, Permission.REPORTS_READ.value,
    },
    Role.TECNICO_LAB: {
        Permission.LAUDO_READ.value, Permission.LAB_READ.value, Permission.LAB_WRITE.value,
        Permission.PATIENTS_READ.value, Permission.PROFESSIONALS_READ.value,
    },
}


def permissions_for(role: str) -> Set[str]:
    return set(ROLE_PERMISSIONS.get(role, set()))


def has_permission(role: str, permission: str) -> bool:
    return permission in permissions_for(role)


def is_valid_role(role: str) -> bool:
    return role in ALL_ROLES


def effective_permissions(user: User, db: Session) -> Set[str]:
    allowed = permissions_for(user.role)
    overrides = db.query(RolePermissionGrant).filter_by(hospital_id=user.hospital_id, role=user.role).all()
    for override in overrides:
        if override.granted: allowed.add(override.permission)
        else: allowed.discard(override.permission)
    return allowed

def require_permission(*needed: str) -> Callable:
    def _checker(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        set_tenant_context(db, user.hospital_id)
        allowed = effective_permissions(user, db)
        missing = [permission for permission in needed if permission not in allowed]
        if missing:
            raise ApiError(403, "FORBIDDEN", f"Seu perfil ({user.role}) não tem permissão para esta ação")
        return user
    return _checker


def require_roles(*roles: str) -> Callable:
    allowed = set(roles)

    def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise ApiError(403, "FORBIDDEN", f"Seu perfil ({user.role}) não tem permissão para esta ação")
        return user
    return _checker
