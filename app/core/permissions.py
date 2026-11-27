"""Backend RBAC primitives and actor context (SRS §2, NFR-01, D-06, 07_PHASE2_READINESS)."""

from dataclasses import dataclass
from enum import StrEnum

from app.core.errors import AuthError, ForbiddenError


class RoleCode(StrEnum):
    """Internal system roles defined in SRS §2."""

    SAL = "SAL"
    DSP = "DSP"
    WHS = "WHS"
    FIN = "FIN"
    MGR = "MGR"
    ADM = "ADM"


class ActorType(StrEnum):
    """Actor classification for audit and Phase 2 SERVICE separation."""

    HUMAN = "HUMAN"
    SERVICE = "SERVICE"
    PUBLIC = "PUBLIC"
    SYSTEM = "SYSTEM"


@dataclass(frozen=True, slots=True)
class Actor:
    """Authenticated (or public/system) actor passed into service methods."""

    user_id: int | None
    username: str | None
    actor_type: ActorType
    roles: frozenset[RoleCode]
    is_active: bool = True

    def has_role(self, role: RoleCode) -> bool:
        """Return True iff the actor explicitly holds the given role (no implicit MGR)."""
        return self.is_active and role in self.roles

    def has_any_role(self, *allowed: RoleCode) -> bool:
        """Return True iff the actor holds at least one of the allowed roles (role union)."""
        return self.is_active and any(r in self.roles for r in allowed)


PUBLIC_ACTOR = Actor(
    user_id=None,
    username=None,
    actor_type=ActorType.PUBLIC,
    roles=frozenset(),
    is_active=True,
)

SYSTEM_ACTOR = Actor(
    user_id=None,
    username="system",
    actor_type=ActorType.SYSTEM,
    roles=frozenset(),
    is_active=True,
)


def require_authenticated(actor: Actor) -> Actor:
    """Ensure actor is an active authenticated user."""
    if actor.user_id is None or not actor.is_active:
        raise AuthError("Authentication required.")
    return actor


def require_any_role(actor: Actor, *allowed: RoleCode) -> Actor:
    """Enforce role union check in the service layer (backend RBAC, NFR-01)."""
    require_authenticated(actor)
    if not actor.has_any_role(*allowed):
        raise ForbiddenError("Insufficient role permissions for this operation.")
    return actor
