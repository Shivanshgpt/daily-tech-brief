"""Central configuration.

Reads settings from environment variables (loaded from a local .env when
present). On Streamlit Community Cloud the same values are provided via the
app's Secrets manager, which Streamlit exposes as environment variables.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

# Load .env for local development. On a deployed host the real environment
# variables / secrets take precedence and this is a harmless no-op.
load_dotenv()


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


# --- LLM (Google Gemini) -----------------------------------------------------
# GOOGLE_API_KEY is the standard name; GEMINI_API_KEY is accepted as a fallback.
GOOGLE_API_KEY: str = (
    os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or ""
).strip()
# Fast + free-tier model, well suited to short structured analysis.
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

# --- News fetching -----------------------------------------------------------
MAX_ARTICLES: int = _get_int("MAX_ARTICLES", 8)

# --- Caching -----------------------------------------------------------------
CACHE_TTL_SECONDS: int = _get_int("CACHE_TTL_SECONDS", 3600)  # 1 hour
CACHE_DIR: str = os.getenv("CACHE_DIR", ".cache").strip()


def api_key_available() -> bool:
    """True when a Google Gemini key is configured."""
    return bool(GOOGLE_API_KEY)
