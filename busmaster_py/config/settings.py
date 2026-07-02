"""Persisted application settings (JSON, replaces BUSMASTER's .cfx)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


def _config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    d = Path(base) / "busmaster_py"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class AppSettings:
    driver: str = "Simulator"
    channel_index: int = 0
    bitrate: int = 500_000
    data_bitrate: int = 2_000_000
    fd_enabled: bool = False
    listen_only: bool = False
    last_dbc: str = ""
    interpreted_view: bool = True
    recent_files: list[str] = field(default_factory=list)

    @classmethod
    def path(cls) -> Path:
        return _config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "AppSettings":
        p = cls.path()
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})
            except Exception:  # noqa: BLE001
                pass
        return cls()

    def save(self) -> None:
        self.path().write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
