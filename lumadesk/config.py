"""Paths and the settings schema (single source of truth for defaults + bounds, D21)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_DIRNAME = ".lumadesk"


def default_data_dir() -> Path:
    return Path.home() / APP_DIRNAME


def prepare_data_dir(path: Path | str | None = None) -> Path:
    """Create the data dir (0700 where supported) and return it."""
    p = Path(path) if path is not None else default_data_dir()
    p.mkdir(parents=True, exist_ok=True)
    if p.is_file():
        raise NotADirectoryError(f"data dir is a file: {p}")
    try:
        os.chmod(p, 0o700)
    except OSError:
        pass  # Windows: ACLs instead of POSIX bits
    return p


def db_path(data_dir: Path) -> Path:
    return data_dir / "config.db"


def secret_path(data_dir: Path) -> Path:
    return data_dir / "secret.key"


def logs_dir(data_dir: Path) -> Path:
    d = data_dir / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass(frozen=True)
class Setting:
    default: object
    lo: int
    hi: int
    kind: str  # "int" or "bool"

    def coerce(self, value: object) -> object:
        """Validate and normalise a value; raise ValueError when out of bounds."""
        if self.kind == "bool":
            if isinstance(value, bool):
                return value
            if isinstance(value, int) and value in (0, 1):
                return bool(value)
            if isinstance(value, str) and value.lower() in ("true", "false", "1", "0"):
                return value.lower() in ("true", "1")
            raise ValueError(f"expected boolean, got {value!r}")
        if isinstance(value, bool) or not isinstance(value, int):
            if isinstance(value, str) and value.strip().lstrip("-").isdigit():
                value = int(value.strip())
            else:
                raise ValueError(f"expected integer, got {value!r}")
        if not (self.lo <= value <= self.hi):
            raise ValueError(f"out of bounds [{self.lo},{self.hi}]: {value}")
        return value

    def parse(self, raw: str) -> object:
        if self.kind == "bool":
            return raw == "1"
        return int(raw)

    def dump(self, value: object) -> str:
        if self.kind == "bool":
            return "1" if value else "0"
        return str(value)


SETTINGS_SPEC: dict[str, Setting] = {
    # D6
    "session_timeout_min": Setting(15, 1, 1440, "int"),
    # D5
    "session_max_hours": Setting(12, 1, 168, "int"),
    # D15
    "max_viewers": Setting(1, 1, 8, "int"),
    # D12
    "fps": Setting(12, 1, 30, "int"),
    "jpeg_quality": Setting(60, 10, 95, "int"),
    "max_width": Setting(1600, 320, 3840, "int"),
    "monitor_index": Setting(0, 0, 8, "int"),
    # D11
    "view_only": Setting(False, 0, 1, "bool"),
    # D10
    "require_approval": Setting(True, 0, 1, "bool"),
    "unattended": Setting(False, 0, 1, "bool"),
    # D11 / D17
    "shell_enabled": Setting(False, 0, 1, "bool"),
    # D21
    "log_retention_days": Setting(7, 1, 365, "int"),
}


def default_settings() -> dict[str, object]:
    return {name: spec.default for name, spec in SETTINGS_SPEC.items()}
