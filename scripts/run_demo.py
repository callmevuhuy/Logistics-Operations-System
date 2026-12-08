"""Single-command demo launcher outside app/ (D-51, Q-22).

Starts:
  1. Stage 2 AI Gateway (isolated ai_enhancement/.venv) bound strictly to 127.0.0.1:8100
  2. Phase 1 App (isolated .venv) on 127.0.0.1:8000 with AI_GATEWAY_URL=http://127.0.0.1:8100

Phase 1 and Stage 2 stay strictly process- and venv-isolated (AGENTS.md rule 8).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _venv_python(venv_dir: Path) -> Path:
    win = venv_dir / "Scripts" / "python.exe"
    if win.exists():
        return win
    return venv_dir / "bin" / "python"


def _load_dotenv(env_path: Path) -> dict[str, str]:
    """Read key=value pairs from .env so stale VSCode terminal env vars never desync services."""
    loaded: dict[str, str] = {}
    if not env_path.is_file():
        return loaded
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        clean_key = key.strip()
        clean_val = value.strip()
        if len(clean_val) >= 2 and clean_val[0] == clean_val[-1] and clean_val[0] in {"'", '"'}:
            clean_val = clean_val[1:-1]
        if clean_key:
            loaded[clean_key] = clean_val
    return loaded


def main() -> int:
    p1_py = _venv_python(ROOT / ".venv")
    ai_py = _venv_python(ROOT / "ai_enhancement" / ".venv")
    if not p1_py.exists() or not ai_py.exists():
        print("Missing .venv or ai_enhancement/.venv", file=sys.stderr)
        return 1

    dotenv_vars = _load_dotenv(ROOT / ".env")
    base_env = os.environ.copy()
    base_env.update(dotenv_vars)

    ai_env = base_env.copy()
    ai_env.setdefault("PHASE1_BASE_URL", "http://127.0.0.1:8000")
    p1_env = base_env.copy()
    p1_env["AI_GATEWAY_URL"] = "http://127.0.0.1:8100"

    gw_proc = subprocess.Popen(
        [str(ai_py), "-m", "ai_enhancement.gateway.server"],
        cwd=str(ROOT),
        env=ai_env,
    )
    p1_proc = subprocess.Popen(
        [
            str(p1_py),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=str(ROOT),
        env=p1_env,
    )

    print("Running Phase 1 on http://127.0.0.1:8000 (AI gateway internal on 127.0.0.1:8100).")
    print("Press Ctrl+C to stop both services.")
    try:
        while True:
            if gw_proc.poll() is not None or p1_proc.poll() is not None:
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for proc in (p1_proc, gw_proc):
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
        for proc in (p1_proc, gw_proc):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
