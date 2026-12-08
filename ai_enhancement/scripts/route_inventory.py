"""Print a security inventory of all Stage 2 AI Gateway FastAPI routes."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from fastapi.routing import APIRoute

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_enhancement.gateway.app import create_ai_gateway_app  # noqa: E402


def _collect_dependency_names(dependant: Any) -> list[str]:
    names: list[str] = []
    if dependant is None:
        return names
    call = getattr(dependant, "call", None)
    if call is not None:
        name = getattr(call, "__name__", repr(call))
        names.append(str(name))
    for sub in getattr(dependant, "dependencies", ()) or ():
        names.extend(_collect_dependency_names(sub))
    return names


def collect_route_inventory() -> list[dict[str, Any]]:
    """Return sorted route metadata including detected authentication dependencies."""
    app = create_ai_gateway_app()
    rows: list[dict[str, Any]] = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        dep_names = _collect_dependency_names(route.dependant)
        auth_deps = [
            n
            for n in dep_names
            if any(
                tok in n.lower()
                for tok in ("delegation", "require_roles", "require_admin", "require_auth")
            )
        ]
        rows.append(
            {
                "path": route.path,
                "methods": sorted(
                    m for m in (route.methods or set()) if m not in {"HEAD", "OPTIONS"}
                ),
                "endpoint": route.name,
                "has_auth": bool(auth_deps),
                "auth_dependencies": sorted(set(auth_deps)),
            }
        )
    rows.sort(key=lambda r: (r["path"], ",".join(r["methods"])))
    return rows


def main() -> None:
    rows = collect_route_inventory()
    print(json.dumps(rows, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
