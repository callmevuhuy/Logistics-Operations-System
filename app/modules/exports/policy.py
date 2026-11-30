"""Role-scoping policies per CSV export dataset (`ADM-06`, `NFR-01`)."""

from app.core.errors import NotFoundError
from app.core.permissions import Actor, RoleCode, require_any_role

EXPORT_DATASET_ROLES: dict[str, tuple[RoleCode, ...]] = {
    "orders": (RoleCode.SAL, RoleCode.FIN, RoleCode.MGR),
    "payments": (RoleCode.FIN, RoleCode.MGR),
    "trips": (RoleCode.DSP, RoleCode.MGR),
    "rentals": (RoleCode.DSP, RoleCode.MGR),
    "warehouse-stock": (RoleCode.WHS, RoleCode.MGR),
    "audit": (RoleCode.MGR, RoleCode.ADM),
}


def require_export_access(actor: Actor, dataset: str) -> Actor:
    """Ensure dataset exists and actor holds an authorized HUMAN role for exporting it."""
    roles = EXPORT_DATASET_ROLES.get(dataset)
    if roles is None:
        raise NotFoundError(f"Export dataset '{dataset}' not found.")
    return require_any_role(actor, *roles)
