"""Live Gemini Developer API model discovery & 1-token probe (P1.4, Q-25 / G-2).

Never prints or persists GEMINI_API_KEY; prints presence & length only.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

from ai_enhancement.pii_masker import redact_secrets  # noqa: E402

CANDIDATES = (
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
)


def _load_api_key() -> str:
    val = os.environ.get("GEMINI_API_KEY", "").strip()
    if val:
        return val
    env_file = ROOT / ".env"
    if env_file.is_file():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "GEMINI_API_KEY":
                return v.strip().strip('"').strip("'")
    return ""


def main() -> int:
    key = _load_api_key()
    out_lines = [
        "# Gemini Live Probe Report (P1.4 / Q-25)",
        "",
        f"- Key loaded: `{bool(key)}` (length={len(key)})",
    ]
    if not key:
        out_lines.append("- Result: **BLOCKED** (no GEMINI_API_KEY found).")
        report = "\n".join(out_lines) + "\n"
        out_path = ROOT / "docs" / "handoff" / "overhaul" / "gemini_probe.md"
        out_path.write_text(report, encoding="utf-8")
        print(report)
        return 1

    client = genai.Client(
        api_key=key,
        http_options=types.HttpOptions(
            timeout=15_000,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )

    discovered: list[str] = []
    list_err = ""
    try:
        for model_obj in client.models.list():
            name = str(getattr(model_obj, "name", "") or "")
            if name.startswith("models/"):
                name = name[len("models/") :]
            if "gemini" in name.lower():
                discovered.append(name)
    except Exception as exc:
        list_err = f"{type(exc).__name__}: {redact_secrets(str(exc))[:160]}"

    discovered = sorted(set(discovered))
    out_lines.append(f"- `models.list()` count (gemini*): `{len(discovered)}`")
    if list_err:
        out_lines.append(f"- `models.list()` error: `{list_err}`")
    else:
        sample = discovered[:30]
        out_lines.append("- Discovered models (up to 30): " + ", ".join(f"`{x}`" for x in sample))

    out_lines.extend(
        [
            "",
            "## Candidate 1-token Generation Probe",
            "",
            "| Candidate | In `models.list` | Status | Latency (ms) | Detail |",
            "|---|---|---|---|---|",
        ]
    )

    probe_list = list(CANDIDATES)
    for disc in discovered:
        if (
            any(tok in disc for tok in ("flash", "pro"))
            and disc not in probe_list
            and len(probe_list) < 12
        ):
            if not any(
                bad in disc for bad in ("tts", "image", "audio", "embedding", "live", "thinking")
            ):
                probe_list.append(disc)

    for model_name in probe_list:
        in_list = model_name in discovered
        t0 = time.perf_counter()
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents="Reply with OK",
                config=types.GenerateContentConfig(max_output_tokens=8, temperature=0.0),
            )
            ms = round((time.perf_counter() - t0) * 1000, 1)
            txt = (getattr(resp, "text", None) or "").strip().replace("\n", " ")[:40]
            out_lines.append(f"| `{model_name}` | `{in_list}` | **OK** | {ms} | `{txt}` |")
        except Exception as exc:
            ms = round((time.perf_counter() - t0) * 1000, 1)
            msg = redact_secrets(str(exc)).replace("\n", " ").replace("|", "/")[:120]
            out_lines.append(
                f"| `{model_name}` | `{in_list}` | FAIL | {ms} | `{type(exc).__name__}: {msg}` |"
            )

    report = "\n".join(out_lines) + "\n"
    out_path = ROOT / "docs" / "handoff" / "overhaul" / "gemini_probe.md"
    out_path.write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
