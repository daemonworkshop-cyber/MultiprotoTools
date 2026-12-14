"""Пути приложения: каталог программы и каталог данных пользователя."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def resolve_base_dir() -> Path:
    """Каталог приложения (рядом с exe или корень проекта при запуске из исходников)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    # src/mbtools/core/paths.py -> корень проекта
    return Path(__file__).resolve().parents[3]


def resolve_data_dir() -> Path:
    """Каталог данных пользователя (%APPDATA%/MB_Tools)."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / ".config"
    return base / "MB_Tools"
