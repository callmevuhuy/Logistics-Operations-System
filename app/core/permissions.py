"""Backend RBAC primitives, delegation scope intersection, and actor context (NFR-01, H-02)."""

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


ALLOWED_READ_SCOPES: frozenset[str] = frozenset(
    {
        "read:requests",
        "read:customers",
        "read:quotes",
        "read:orders",
        "read:fleet",
        "read:transport",
        "read:rental",
        "read:warehouse",
        "read:payments",
        "read:metrics",
        "read:audit",
        "read:flags",
        "read:attachments",
    }
)


@dataclass(frozen=True, slots=True)
class Actor:
    """Authenticated (or public/system) actor passed into service methods."""

    user_id: int | None
    username: str | None
    actor_type: ActorType
    roles: frozenset[RoleCode]
    is_active: bool = True
    on_behalf_of_user_id: int | None = None
    scopes: frozenset[str] | None = None
    ai_run_id: str | None = None

    def has_role(self, role: RoleCode) -> bool:
        """Return True iff the actor explicitly holds the given role (no implicit MGR)."""
        return self.is_active and role in self.roles

    def has_any_role(self, *allowed: RoleCode) -> bool:
        """Return True iff the actor holds at least one of the allowed roles (role union)."""
        return self.is_active and any(r in self.roles for r in allowed)

    def has_scope(self, scope: str) -> bool:
        """For SERVICE calls, check read-only scope intersection (docs/12 §3)."""
        if self.scopes is None:
            return True
        return scope in self.scopes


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


def require_any_role(
    actor: Actor,
    *allowed: RoleCode,
    required_scope: str | None = None,
) -> Actor:
    """Enforce role union and optional delegated read scope in the service layer (NFR-01, H-02)."""
    require_authenticated(actor)
    if actor.actor_type == ActorType.SERVICE and required_scope is None:
        # Stage 2 rule: SERVICE credentials are strictly read-only (D-29, docs/12 §3).
        raise ForbiddenError("Service credentials cannot perform write operations.")
    if required_scope is not None and not actor.has_scope(required_scope):
        raise ForbiddenError("Credential scope does not permit this operation.")
    if not actor.has_any_role(*allowed):
        raise ForbiddenError("Insufficient role permissions for this operation.")
    return actor
