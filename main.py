"""Root entry point for MedAgents API server.

Enables running via:
    uvicorn main:app --reload --port 8000
or:
    python main.py
or standard:
    uvicorn src.api.main:app --reload --port 8000
"""

import sys
from pathlib import Path

# Ensure root directory is on sys.path
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.main import app  # noqa: E402

__all__ = ["app"]

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.api.main:app", host="127.0.0.1", port=8000, reload=True)
