"""Settings: a TOML file for behaviour, the environment for credentials.

The API key is never read from the TOML file. It comes from the environment
(`VAN_API_KEY`) or from Google Secret Manager (`VAN_API_KEY_SECRET`), so the
config file can be committed and reviewed like any other code.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field, fields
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
    def from_mapping(cls, data: dict[str, Any], folder: str | Path = ".") -> Config:
        if _holds_a_key(data):
            raise ConfigError("put the API key in VAN_API_KEY or Secret Manager, not in the config file")
        _check_tables(data)
        _check_kinds(data)
        van = data.get("van", {})
        privacy = data.get("privacy", {})
        names = privacy.get("names", "initial")
        if names not in ("full", "initial", "none"):
            raise ConfigError(f"privacy.names must be full, initial or none, not {names!r}")
        try:
            mode = int(van.get("database_mode", 1))
        except (TypeError, ValueError):
            mode = None
        if mode not in (0, 1):
            raise ConfigError("van.database_mode must be 0 (My Voters) or 1 (My Campaign)")
        writes = dict(data.get("writes", {}))
        unknown = set(writes) - set(WRITE_TOOLS)
        if unknown:
            raise ConfigError(f"unknown write tool(s) in [writes]: {', '.join(sorted(unknown))}")
        for tool, on in writes.items():
            if not isinstance(on, bool):       # "false" in quotes would otherwise turn it on
                raise ConfigError(f"writes.{tool} must be true or false, with no quotes, not {on!r}")
        try:
            limits = Limits(**data.get("limits", {}))
            programs = tuple(load_programs(data.get("programs", []), folder))
            pull = PullSettings.from_mapping(data)
        except (ProgramConfigError, TypeError) as exc:
            raise ConfigError(str(exc)) from None
        except (ValueError, AttributeError):
            raise ConfigError("a setting under [pull], [export] or [[programs]] has the wrong kind of value; "
                              "ngpvan-mcp.example.toml shows each one") from None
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
        try:
            with Path(path).open("rb") as fh:
                data = tomllib.load(fh)
        except OSError as exc:
            raise ConfigError(f"can't read the settings file {path} ({exc.strerror})") from None
        except ValueError as exc:
            raise ConfigError(f"the settings file {path} isn't valid TOML: {exc}") from None
        return cls.from_mapping(data, Path(path).parent)


class ConfigError(ValueError):
    pass


def _check_tables(data: dict[str, Any]) -> None:
    for table in ("van", "privacy", "writes", "limits", "pull", "export", "audit", "store"):
        if not isinstance(data.get(table, {}), dict):
            raise ConfigError(f"{table} is a table of settings, under a [{table}] line of its own")
    programs = data.get("programs", [])
    if not isinstance(programs, list) or not all(isinstance(x, dict) for x in programs):
        raise ConfigError("programs are tables, each under a [[programs]] line of its own")


def _check_kinds(data: dict[str, Any]) -> None:
    """Numbers, text and lists are what they should be, so a wrong one is one plain line at the start and not an error on
    the first question. The line names the setting and never shows what was typed."""
    for table, settings in (("limits", Limits), ("pull", PullSettings)):
        kinds = {f.name: str(f.type) for f in fields(settings)}
        for name, value in data.get(table, {}).items():
            whole = kinds.get(name, "").startswith("int")
            if (whole or kinds.get(name) == "float") and (type(value) not in ((int,) if whole else (int, float)) or value < 0):
                raise ConfigError(f"{table}.{name} must be a {'whole ' * whole}number, with no quotes")
    for table, name in (("van", "app_name"), ("van", "base_url"), ("store", "path"), ("audit", "path"), ("pull", "precinct_field")):
        if not isinstance(data.get(table, {}).get(name, ""), str):
            raise ConfigError(f"{table}.{name} must be text, in quotes")
    for name in ("survey_responses", "activist_codes"):
        if not isinstance(data.get("pull", {}).get(name, True), bool):
            raise ConfigError(f"pull.{name} must be true or false, with no quotes")
        given = data.get("export", {}).get(name, {})
        if not isinstance(given, dict) or set(given) - {"recorded_by", "contact"} or not all(
                isinstance(v, str) for v in given.values()):
            raise ConfigError(f"[export.{name}] takes recorded_by and contact, each a column's name in quotes")
    for program in data.get("programs", []):
        for name in ("offices", "door_contact_types", "contacted_results", "door_input_types", "bulk_input_types"):
            given = program.get(name, [])
            if not isinstance(given, list) or not all(isinstance(x, str) for x in given):
                raise ConfigError(f'{name} is a list of names in quotes, like ["North", "South"]')
        if type(program.get("doors_per_canvasser_day", 0)) not in (int, float):
            raise ConfigError("doors_per_canvasser_day must be a number, with no quotes")


def _holds_a_key(value: Any) -> bool:
    """Is there a setting named like a key or a password, or a value shaped like a VAN key (a GUID, with its database mode
    or without), however it's spelled and whichever table it's in?"""
    if isinstance(value, dict):
        return any(re.sub("[^a-z]", "", str(k).lower()) in _KEY_NAMES or _holds_a_key(v) for k, v in value.items())
    if isinstance(value, list):
        return any(_holds_a_key(v) for v in value)
    return isinstance(value, str) and _VAN_KEY.fullmatch(value.strip()) is not None


_KEY_NAMES = {"apikey", "vanapikey", "key", "password", "token", "secret"}
_VAN_KEY = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}(\|\d)?", re.IGNORECASE)
