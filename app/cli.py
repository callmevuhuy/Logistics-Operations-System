"""Operational CLI entrypoints (bootstrap admin via env vars per D-15)."""

import argparse
import os
import sys

from app.core.db import get_session_factory
from app.core.errors import AppError
from app.modules.admin.service import create_bootstrap_admin


def _cmd_create_admin() -> int:
    username = os.environ.get("ADMIN_USERNAME", "").strip()
    password = os.environ.get("ADMIN_PASSWORD", "")
    display_name = os.environ.get("ADMIN_DISPLAY_NAME", "System Administrator").strip()
    if not username or not password:
        print(
            "ADMIN_USERNAME and ADMIN_PASSWORD environment variables are required.",
            file=sys.stderr,
        )
        return 1

    factory = get_session_factory()
    with factory() as session:
        try:
            user = create_bootstrap_admin(
                session,
                username=username,
                display_name=display_name,
                password=password,
            )
        except AppError as exc:
            print(f"Error: {exc.message}", file=sys.stderr)
            return 1
    print(f"Created admin user '{user.username}' (id={user.id}).")
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint: python -m app.cli create-admin."""
    parser = argparse.ArgumentParser(description="Logistics Ops operational CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser(
        "create-admin",
        help="Create initial ADM account from ADMIN_USERNAME/ADMIN_PASSWORD env vars.",
    )
    args = parser.parse_args(argv)
    if args.command == "create-admin":
        return _cmd_create_admin()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
