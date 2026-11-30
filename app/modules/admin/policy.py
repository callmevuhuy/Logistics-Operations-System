"""Admin authorization policies (ADM-02, ADM-04, H-01, H-05, D-06)."""

from app.core.errors import ForbiddenError
from app.core.permissions import Actor, RoleCode, require_any_role

# D-06: ADM sees audit entries only for auth/role/catalog/CMS/flag configuration objects.
ADM_VISIBLE_AUDIT_TYPES: frozenset[str] = frozenset(
    {
        "user",
        "user_role",
        "role",
        "service_credential",
        "feature_flag",
        "catalog_service",
        "catalog_vehicle_type",
        "catalog_unit",
        "warehouse_info",
        "company_contact",
        "cms_page",
        "cms_page_revision",
    }
)


def require_admin(actor: Actor) -> Actor:
    """Require ADM role for write/admin configuration actions."""
    return require_any_role(actor, RoleCode.ADM)


def require_audit_reader(actor: Actor) -> tuple[Actor, bool]:
    """Require MGR or ADM (with read:audit if delegated); return (actor, is_mgr_scope)."""
    require_any_role(actor, RoleCode.MGR, RoleCode.ADM, required_scope="read:audit")
    if not actor.has_any_role(RoleCode.MGR, RoleCode.ADM):
        raise ForbiddenError("Insufficient role permissions for audit log.")
    return actor, actor.has_role(RoleCode.MGR)
