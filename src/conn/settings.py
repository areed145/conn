"""Configuration: one YAML file, then ``CONN_*`` environment variables, then keyword overrides.

Conn keeps no data, so unlike the other pieces it has no store and no Relay connection of its own: it reads each
neighbor's API, including Relay's.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

_TOKEN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HttpConfig(Model):
    host: str = "0.0.0.0"
    port: int = 8090
    token: str | None = None


class Neighbor(Model):
    """One piece Conn shows: where its API is, and the token to use."""

    url: str
    token: str | None = None
    timeout: float = 3.0

    @field_validator("token")
    @classmethod
    def _env(cls, v: str | None) -> str | None:
        """``${NAME}`` reads the environment, so tokens stay out of config files."""
        if v and v.startswith("${") and v.endswith("}"):
            return os.environ.get(v[2:-1]) or None
        return v


class LiveConfig(Model):
    """Live updates: follow Relay's tail and redraw only the panels a message touches."""

    enabled: bool = True
    watch: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Subject patterns per panel, replacing the panel's own (an empty list turns live updates off for it)")
    retry: float = Field(5.0, description="Seconds to wait before following the tail again after it drops")


class Config(Model):
    site: str = "local"
    viewer: str = Field("me", description="Whose work the console shows, until the shared sign-in says who is looking")
    http: HttpConfig = Field(default_factory=HttpConfig)
    neighbors: dict[str, Neighbor] = Field(default_factory=dict)
    panels: list[str] = Field(default_factory=lambda: ["health", "alerts", "work", "cases", "commands", "answers"])
    live: LiveConfig = Field(default_factory=LiveConfig)

    @field_validator("site")
    @classmethod
    def _site(cls, v: str) -> str:
        if not _TOKEN.match(v):
            raise ValueError(f"{v!r} must be lowercase letters, digits, '-' or '_'")
        return v


ENV = {"CONN_SITE": ("site",), "CONN_TOKEN": ("http", "token"), "CONN_PORT": ("http", "port"), "CONN_VIEWER": ("viewer",)}


def load_config(path: str | Path | None = None, **overrides: Any) -> Config:
    """Read ``path`` (or ``$CONN_CONFIG``), then ``CONN_*`` variables, then ``overrides``."""
    path = path or os.environ.get("CONN_CONFIG")
    raw: dict[str, Any] = {}
    if path and Path(path).exists():
        raw = yaml.safe_load(Path(path).read_text()) or {}
    for var, keys in ENV.items():
        if var in os.environ:
            node = raw
            for k in keys[:-1]:
                node = node.setdefault(k, {})
            node[keys[-1]] = os.environ[var]
    raw.update({k: v for k, v in overrides.items() if v is not None})
    return Config.model_validate(raw)
