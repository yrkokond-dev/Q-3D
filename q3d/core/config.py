"""Настройки приложения и список недавних проектов."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_DIR_NAME = "Q-3D"

DEFAULTS: dict[str, Any] = {
    "theme": "dark",                # dark | light
    "mouse_scheme": "cad",          # cad
    "density": 7850.0,              # кг/м³
    "recent": [],                   # список путей к .q3d
    "snap_step": 1.0,               # шаг сетки/привязки, мм
    "stl_deflection": 0.05,         # допуск хорды STL, мм
    "stl_ascii": False,
}


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / APP_DIR_NAME
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        d = Path.cwd()
    return d


def _settings_path() -> Path:
    return config_dir() / "settings.json"


def load_settings() -> dict[str, Any]:
    data = dict(DEFAULTS)
    try:
        with open(_settings_path(), "r", encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            data.update(loaded)
    except Exception:
        pass
    if not isinstance(data.get("recent"), list):
        data["recent"] = []
    return data


def save_settings(settings: dict[str, Any]) -> None:
    try:
        with open(_settings_path(), "w", encoding="utf-8") as fh:
            json.dump(settings, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


def add_recent(settings: dict[str, Any], path: str) -> None:
    try:
        path = str(Path(path).resolve())
    except Exception:
        pass
    rec = [p for p in settings.get("recent", []) if os.path.normcase(p) != os.path.normcase(path)]
    rec.insert(0, path)
    settings["recent"] = rec[:5]
    save_settings(settings)


def remove_recent(settings: dict[str, Any], path: str) -> None:
    settings["recent"] = [p for p in settings.get("recent", []) if os.path.normcase(p) != os.path.normcase(path)]
    save_settings(settings)
