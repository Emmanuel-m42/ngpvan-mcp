"""Settings: a TOML file for behaviour, the environment for credentials.

The API key is never read from the TOML file. It comes from the environment
(`VAN_API_KEY`) or from Google Secret Manager (`VAN_API_KEY_SECRET`), so the
config file can be committed and reviewed like any other code.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .export import PullSettings
from .privacy import NamePolicy
from .programs import Program, ProgramConfigError, load_programs

WRITE_TOOLS = ("record_roster_decision",)


@dataclass(frozen=True)
class Limits:
    requests_per_second: float = 5.0
    burst: int = 5
    max_retries: int = 4
    max_items: int = 40
    max_result_chars: int = 24_000
    timeout_seconds: float = 30.0


@dataclass(frozen=True)
class Config:
    app_name: str = "ngpvan-mcp"
    database_mode: int = 1  # 0 My Voters, 1 My Campaign
    base_url: str = "https://api.securevan.com/v4"
    names: NamePolicy = "initial"
    writes: dict[str, bool] = field(default_factory=dict)
    audit_log: str | None = "~/.local/state/ngpvan-mcp/audit.jsonl"
    store_path: str = "~/.local/state/ngpvan-mcp/van.sqlite"
    limits: Limits = field(default_factory=Limits)
    programs: tuple[Program, ...] = ()
    pull: PullSettings = field(default_factory=PullSettings)

    def write_enabled(self, tool: str) -> bool:
        return bool(self.writes.get(tool, False))

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> Config:
        van = data.get("van", {})
        privacy = data.get("privacy", {})
        names = privacy.get("names", "initial")
        if names not in ("full", "initial", "none"):
            raise ConfigError(f"privacy.names must be full, initial or none, not {names!r}")
        mode = int(van.get("database_mode", 1))
        if mode not in (0, 1):
            raise ConfigError("van.database_mode must be 0 (My Voters) or 1 (My Campaign)")
        writes = {k: bool(v) for k, v in data.get("writes", {}).items()}
        unknown = set(writes) - set(WRITE_TOOLS)
        if unknown:
            raise ConfigError(f"unknown write tool(s) in [writes]: {', '.join(sorted(unknown))}")
        if "api_key" in van or "api_key" in data:
            raise ConfigError("put the API key in VAN_API_KEY or Secret Manager, not in the config file")
        try:
            programs = tuple(load_programs(data.get("programs", [])))
            pull = PullSettings.from_mapping(data)
        except (ProgramConfigError, TypeError) as exc:
            raise ConfigError(str(exc)) from None
        limits = Limits(**data.get("limits", {}))
        audit = data.get("audit", {}).get("path", cls.audit_log)
        return cls(
            app_name=van.get("app_name", cls.app_name),
            database_mode=mode,
            base_url=van.get("base_url", cls.base_url),
            names=names,
            writes=writes,
            audit_log=audit or None,
            store_path=data.get("store", {}).get("path", cls.store_path),
            limits=limits,
            programs=programs,
            pull=pull,
        )

    @classmethod
    def load(cls, path: str | os.PathLike[str] | None) -> Config:
        if path is None:
            return cls()
        with Path(path).open("rb") as fh:
            return cls.from_mapping(tomllib.load(fh))


class ConfigError(ValueError):
    pass
