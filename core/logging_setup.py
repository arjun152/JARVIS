"""Application logging: rotating file log + console, with old-log cleanup."""
import logging
import logging.handlers
import time

from core import paths

_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def setup(level: int = logging.INFO, retention_days: int = 14) -> None:
    root = logging.getLogger()
    if any(getattr(h, "_jarvis", False) for h in root.handlers):
        return  # already configured
    root.setLevel(level)

    file_handler = logging.handlers.RotatingFileHandler(
        paths.log_dir() / "jarvis.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(logging.Formatter(_FORMAT))
    file_handler._jarvis = True  # type: ignore[attr-defined]
    root.addHandler(file_handler)

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(levelname)-8s %(message)s"))
    console._jarvis = True  # type: ignore[attr-defined]
    root.addHandler(console)

    _purge_old_logs(retention_days)


def _purge_old_logs(retention_days: int) -> None:
    cutoff = time.time() - retention_days * 86400
    for file in paths.log_dir().glob("*.log*"):
        try:
            if file.stat().st_mtime < cutoff:
                file.unlink()
        except OSError:
            logging.getLogger(__name__).warning("Could not delete old log %s", file)
