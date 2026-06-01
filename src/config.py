"""Central configuration, loaded from environment / .env."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the project root (parent of this file's package dir).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY", "").strip()
OCR_MODEL = os.getenv("MISTRAL_OCR_MODEL", "mistral-ocr-latest").strip()
CHAT_MODEL = os.getenv("MISTRAL_CHAT_MODEL", "mistral-small-latest").strip()

INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"


def require_api_key() -> str:
    """Return the Mistral API key or raise a clear error if it is missing."""
    if not MISTRAL_API_KEY:
        raise RuntimeError(
            "MISTRAL_API_KEY is not set. Copy .env.example to .env and add your key, "
            "or export MISTRAL_API_KEY in your shell."
        )
    return MISTRAL_API_KEY
