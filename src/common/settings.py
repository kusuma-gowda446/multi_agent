"""
Load KEY=VALUE settings from a .env file into the environment.
Owner: Poojitha (Data path, privacy and security).
Docs: docs/SETUP.md section 4, docs/DEMO.md section 1.

Standard library only, so it works the same on Linux, macOS and Windows. A variable that is
already set in the environment wins over the file. Tests set MEDAGENTS_SKIP_DOTENV so a
developer's .env (for example a live LLM) never changes test behaviour.
"""

import os
from pathlib import Path


def load_dotenv(path: Path | str) -> list[str]:
    """Set each KEY=VALUE from the file unless KEY is already set. Returns the keys set."""
    p = Path(path)
    if os.environ.get("MEDAGENTS_SKIP_DOTENV") or not p.is_file():
        return []
    loaded: list[str] = []
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if value[:1] in ("'", '"') and value[-1:] == value[:1] and len(value) >= 2:
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded
