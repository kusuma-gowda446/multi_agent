"""Test-wide settings: never read a developer's .env (src/common/settings.py)."""

import os

os.environ["MEDAGENTS_SKIP_DOTENV"] = "1"
