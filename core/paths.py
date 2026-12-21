"""Central place for every filesystem location JARVIS uses."""
import os
from pathlib import Path


def app_dir() -> Path:
    """User data folder: %APPDATA%\\Jarvis on Windows (falls back to ~/.jarvis elsewhere)."""
    base = os.environ.get("APPDATA")
    path = Path(base) / "Jarvis" if base else Path.home() / ".jarvis"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_file() -> Path:
    return app_dir() / "config.json"


def log_dir() -> Path:
    path = app_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_dir() -> Path:
    path = app_dir() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path
