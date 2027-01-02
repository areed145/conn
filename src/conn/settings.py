"""Configuration: one YAML file, then ``CONN_*`` environment variables, then keyword overrides.

Conn keeps no data, so unlike the other pieces it has no store and no Relay connection of its own: it reads each
neighbor's API, including Relay's.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ModelWrapValidatorHandler, PrivateAttr, field_validator, model_validator

log = logging.getLogger("conn.settings")

_TOKEN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)  # a value in an error can be a secret


class Caller(Model):
    """A person who comes with a token of their own in place of a sign-in, such as one made up for an exercise."""

    name: str = Field(examples=["nora"])
    token: str | None = Field(None, description="Theirs alone, normally ${ENV_VAR}; a caller without one can't get in")
    exercises: list[str] | None = Field(None, min_length=1, description="The sites of exercises they are made up for, and the "
                                                                        "only ones they may do anything at. Default: any site")

    @field_validator("name")
    @classmethod
    def _person(cls, v: str) -> str:
        if not v.strip() or ":" in v:
            raise ValueError(f"{v!r} is no person's name, and an agent or a service asks each piece itself")
        return v.strip()

    @field_validator("token")
    @classmethod
    def _env(cls, v: str | None) -> str | None:
        return env(v) or None


class HttpConfig(Model):
    host: str = "0.0.0.0"
    port: int = 8090
    token: str | None = None
    console: bool = Field(True, description="Serve the terminal console at /; when false, / is the web page")
    console_sign_in: bool = Field(True, description="A browser gives the token once to open the terminal console")
    console_act: bool = Field(False, description="Whether a console opened without a sign-in may change things")
    consoles: int = Field(8, ge=1, description="How many terminal consoles can be open at once, about 80 MB each")
    callers: list[Caller] = Field(default_factory=list, description="People with a token of their own in place of a sign-in")

    @model_validator(mode="after")
    def _one_each(self) -> HttpConfig:
        tokens = [c.token for c in self.callers if c.token] + ([self.token] if self.token and self.callers else [])
        if len(names := [c.name for c in self.callers]) != len(set(names)):
            raise ValueError("two callers have the same name")
        if len(tokens) != len(set(tokens)):
            raise ValueError("two callers have the same token, or one has http.token")
        return self

    @field_validator("console_sign_in", mode="before")
    @classmethod
    def _blank(cls, v: Any) -> Any:
        """Left empty in an env file means not set, and not set asks for the token."""
        return True if v == "" else v

    @field_validator("token")
    @classmethod
    def _env(cls, v: str | None) -> str | None:
        """Unset is an error, not "no token": that would leave the API open to anyone."""
        if v and not (got := env(v)):
            raise ValueError(f"http.token is {v}, and that variable isn't set")
        return got if v else None


_REF = re.compile(r"\$\{(\w+)\}")


def env(value: str | None) -> str | None:
    """``${NAME}`` reads the environment, so secrets stay out of the file. Unset is the same as no secret.

    It has to be the whole value. With anything around it, the text itself would be the secret.
    """
    if value and (ref := _REF.fullmatch(value)):
        return os.environ.get(ref[1]) or None
    if value and "${" in value:
        raise ValueError('a variable has to be the whole value, as in "${NAME}", with nothing around it and no default')
    return value


class SignInConfig(Model):
    """The OpenID Connect provider people sign in to Conn with."""

    issuer: str = Field(examples=["https://id.example.net"])
    client_id: str
    client_secret: str | None = Field(None, description="Normally ${ENV_VAR}; leave out for a public client")
    url: str = Field(description="Where people open Conn; the provider sends them back to <url>/login/callback")
    scopes: list[str] = Field(default_factory=lambda: ["openid", "profile", "groups"])
    name_claim: str = "preferred_username"
    timeout: float = 5.0

    @field_validator("client_secret")
    @classmethod
    def _env(cls, v: str | None) -> str | None:
        return env(v)


class Neighbor(Model):
    """One piece Conn shows: where its API is, and the token to use."""

    url: str
    token: str | None = None
    timeout: float = 3.0
    sign_in: bool = Field(False, description="It checks sign-ins itself, so it is asked with a person's own token")
    _unset: str | None = PrivateAttr(None)

    @field_validator("token")
    @classmethod
    def _env(cls, v: str | None) -> str | None:
        return env(v)

    @model_validator(mode="wrap")
    @classmethod
    def _remember(cls, data: Any, make: ModelWrapValidatorHandler[Neighbor]) -> Neighbor:
        n = make(data)
        given = data.get("token") if isinstance(data, dict) else None
        if given and n.token is None:
            n._unset = given[2:-1]
        return n

    @property
    def unset(self) -> str | None:
        """The variable that ``token`` names, when it is unset or empty."""
        return self._unset


class LiveConfig(Model):
    """Live updates: follow Relay's tail and redraw only the panels a message touches."""

    enabled: bool = True
    watch: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Subject patterns per panel, replacing the panel's own (an empty list turns live updates off for it)")
    retry: float = Field(5.0, description="Seconds to wait before following the tail again after it drops")


class TrendReading(Model):
    """A thing in Lattice, or one reading, that the terminal console's Trends tab starts with a panel for."""

    entity: str | None = Field(None, examples=["ha_area=lake/garage"], description="A Lattice reference or id")
    namespace: str | None = Field(None, description="The entity's, when it isn't the one Sigint reads")
    tag: str | None = Field(None, examples=["lake/sensor.chest_freezer_temperature"],
                            description="Or one reading, as Sigint's GET /ops/readings names it")
    name: str = Field(description="What its panel is called")
    unit: str | None = Field(None, description="Only for a reading that Sigint has no unit for")

    @model_validator(mode="after")
    def _one(self) -> TrendReading:
        if bool(self.entity) == bool(self.tag):
            raise ValueError("a panel in trends needs either an entity or a tag")
        return self


_SPAN = re.compile(r"(\d+(?:\.\d+)?)\s*(s|m|min|h|d)")


def seconds(span: str) -> float:
    """``15m``, ``2h`` or ``1d`` in seconds."""
    if (m := _SPAN.fullmatch(span.strip())) is None:
        raise ValueError(f"{span!r} is not a time, such as 15m, 2h or 1d")
    return float(m[1]) * {"s": 1, "m": 60, "min": 60, "h": 3600, "d": 86400}[m[2]]


class MeasuresConfig(Model):
    """What is good enough here, from the site's alarm philosophy. Null: the number shows, and nothing says whether it is good."""

    alarms_per_day: float | None = Field(10, ge=0, description="For one person who has other things to do")
    most_in_10min: float | None = Field(10, ge=0, description="More is a flood, as ISA-18.2 has it")
    in_flood_pct: float | None = Field(1, ge=0, description="Percent of the time")
    standing: float | None = Field(0, ge=0, description="Alarms on for more than a day")
    repeating: float | None = Field(0, ge=0, description="Alarms that went off 3 times or more within a day")
    accept_within: dict[str, str] = Field(
        default_factory=lambda: {"urgent": "5m", "high": "15m", "normal": "2h", "low": "1d"},
        description="How soon half the alarms of a priority should be accepted, and the longest one may still be waiting; "
        "a priority left out has no target")
    undecided: float | None = Field(0, ge=0, description="Cases that closed with nobody saying what they decided")
    steps_late: float | None = Field(0, ge=0)
    unrouted: float | None = Field(0, ge=0, description="Pages that reached nobody")
    handover_notes: bool = Field(True, description="Whether every shift's handover should have something written in it")
    unconfirmed: float | None = Field(0, ge=0, description="Commands that weren't seen to work")
    expired: float | None = Field(0, ge=0, description="Commands that nobody approved in time")

    @field_validator("accept_within")
    @classmethod
    def _times(cls, v: dict[str, str]) -> dict[str, str]:
        for span in v.values():
            seconds(span)
        return v


class Background(Model):
    """A picture under the map, from an outside service that serves tiles. It learns which area is looked at, so it is only asked
    for the projects named here."""

    def may_show(self, projects: set[str]) -> bool:
        return bool(projects) and ("*" in self.projects or projects <= set(self.projects))

    name: str = Field(examples=["Streets"])
    url: str = Field(pattern=r"^https?://", examples=["https://tile.openstreetmap.org/{z}/{x}/{y}.png"])
    hosts: list[str] = Field(default_factory=list, description="What {s} in the url stands for, for a service on several hosts")
    attribution: str = Field(description="What the service asks to be shown on the map")
    link: str | None = Field(None, pattern=r"^https?://", description="Where its attribution leads")
    max_zoom: int = Field(19, ge=1, le=24, description="The closest it has tiles for")
    photo: bool = Field(False, description="It is pictures from above, so names and lines are drawn light over it")
    projects: list[str] = Field(min_length=1, description='The Lattice namespaces it may be asked for, or "*" for every one')

    @field_validator("url")
    @classmethod
    def _tiles(cls, v: str) -> str:
        if not all(x in v for x in ("{x}", "{y}", "{z}")):
            raise ValueError("a background's url needs {x}, {y} and {z}")
        return v

    @model_validator(mode="after")
    def _spread(self) -> Background:
        if ("{s}" in self.url) != bool(self.hosts):
            raise ValueError("a background with several hosts needs {s} in its url and the hosts beside it")
        return self


class GrafanaConfig(Model):
    """Conn's own Grafana, which draws its charts (``deploy/grafana``)."""

    url: str = Field(examples=["http://grafana:3000"], description="Where Conn reaches it. Nobody else should be able to")

    @field_validator("url")
    @classmethod
    def _address(cls, v: str) -> str:
        if not re.fullmatch(r"https?://[^/\s]+/?", v):
            raise ValueError(f"{v!r} must be http:// or https://, a host and a port, with no path")
        return v


class Widget(Model):
    """A page of another service, which Conn shows in a frame and never reads."""

    title: str = Field(min_length=1)
    url: str = Field(
        examples=["https://charts.example.net/d-solo/climate/?panelId=2&theme={theme}"],
        description="The page for the frame. {theme} in it becomes light or dark, as Conn is",
    )
    link: str | None = Field(None, description="Where its link goes, when that isn't the page in the frame")

    @field_validator("url", "link")
    @classmethod
    def _address(cls, v: str | None) -> str | None:
        if v is not None and not re.match(r"https?://[^/\s]|/charts/", v):
            raise ValueError(f"{v!r} must be an address that starts with http://, https:// or, for Conn's own charts, /charts/")
        return v


IMAGE = ("image/jpeg", "image/png", "image/webp")  # what a camera may answer with


class Camera(Model):
    """A camera whose stills a case may show, when it is the nearest to what the case is about. None shows unless it is here."""

    name: str = Field(min_length=1, max_length=80, pattern=r"^[^/]+$", examples=["Driveway"])
    entity: str = Field(examples=["ha_entity=lake/camera.driveway"], description="The camera in Lattice, a reference or id")
    namespace: str = Field(examples=["home"], description="The Lattice namespace it is in. Only cases there show it")
    sees: str = Field("sees", description="The relation in Lattice from a camera to what is in its picture")
    still: str = Field(examples=["http://homeassistant.local:8123/api/camera_proxy/camera.driveway"],
                       description="Where its picture from now is")
    then: str | None = Field(None, examples=["http://frigate.local:5000/api/driveway/recordings/{time}/snapshot.jpg"],
                             description="Where a recorder has its picture from {time}, in Unix seconds. None: it keeps none")
    token: str | None = Field(None, description="For both, normally ${ENV_VAR}")
    live: str | None = Field(None, description="Where a person sees it live: the camera's own page or app")
    page: bool = Field(False, description="Whether its own page shows its picture from now too, without any case")

    @field_validator("still", "then", "live")
    @classmethod
    def _address(cls, v: str | None) -> str | None:
        if v is not None and not re.match(r"https?://[^/\s]", v):
            raise ValueError("a camera's addresses must start with http:// or https://")
        return v

    @field_validator("token")
    @classmethod
    def _env(cls, v: str | None) -> str | None:
        return env(v)

    @model_validator(mode="after")
    def _when(self) -> Camera:
        if self.then is not None and "{time}" not in self.then:
            raise ValueError("a camera's then needs {time} in it, or it would show another moment as that one")
        return self


class PracticeSite(Model):
    """A made-up site's simulator, which a person may ask for an upset to practice on."""

    url: str = Field(examples=["${SIMS_URL}:8830"], description="Where it answers. A variable may stand for any part of it")
    token: str = Field(examples=["${SIMS_PRACTICE_TOKEN}"], description="What its simulator.yaml has as practice")
    timeout: float = 10.0
    _unset: list[str] = PrivateAttr(default_factory=list)

    @model_validator(mode="after")
    def _filled(self) -> PracticeSite:
        """One that isn't set turns this site off, and not all of Conn: a practice is less than that."""
        for key in ("url", "token"):
            value = getattr(self, key)
            self._unset += [name for name in _REF.findall(value) if not os.environ.get(name)]
            setattr(self, key, _REF.sub(lambda m: os.environ.get(m[1], ""), value))
        if self.ready and not re.match(r"https?://[^/\s]", self.url):
            raise ValueError("a simulator's url must start with http:// or https://")
        if self.ready and not self.token:
            raise ValueError("a simulator needs a token, so that only Conn can ask it for an upset")
        return self

    @property
    def ready(self) -> bool:
        return not self._unset

    @property
    def unset(self) -> str:
        return " and ".join(dict.fromkeys(self._unset))


class MapConfig(Model):
    backgrounds: list[Background] = Field(default_factory=list, description="None: the map asks nobody outside")


class Config(Model):
    site: str = "local"
    viewer: str = Field("me", description="Whose work the console shows, for whoever hasn't signed in")
    http: HttpConfig = Field(default_factory=HttpConfig)
    sign_in: SignInConfig | None = Field(None, description="Without it, Conn takes the viewer a request names")
    neighbors: dict[str, Neighbor] = Field(default_factory=dict)
    panels: list[str] = Field(default_factory=lambda: ["health", "alerts", "work", "cases", "commands", "answers"])
    hierarchies: list[str] = Field(default_factory=list, description="Lattice's that say where things are; none: every one")
    trends: list[TrendReading] = Field(default_factory=list, max_length=24,
                                       description="What Trends starts with, for whoever has arranged nothing there")
    grafana: GrafanaConfig | None = Field(None, description="Conn's own Grafana, shown at /charts/. None: no charts")
    widgets: list[Widget] = Field(default_factory=list, max_length=24,
                                  description="Pages of other services, such as charts, shown in frames after the panels")
    cameras: list[Camera] = Field(default_factory=list, max_length=100,
                                  description="Those whose stills a case may show. None: no case shows a picture")
    watch: list[str] = Field(default_factory=list, description="Lattice kinds an alarm is picked from; none: every one")
    live: LiveConfig = Field(default_factory=LiveConfig)
    map: MapConfig = Field(default_factory=MapConfig)
    practice: dict[str, PracticeSite] = Field(default_factory=dict, description="The simulators of made-up sites where people "
                                                                                "can practice, each by its site. None: no page")
    menu: str | None = Field(None, description="A script with a menu of the deployment's sites, for the pages' headers")
    measures: MeasuresConfig = Field(default_factory=MeasuresConfig, description="The targets beside how alarms are handled")

    @field_validator("cameras", mode="before")
    @classmethod
    def _addresses(cls, v: Any) -> Any:
        """``${NAME}`` is read from the environment here too. A camera with one that isn't set is left out: a picture on a case
        is no reason for Conn not to start."""
        kept = []
        for c in v if isinstance(v, list) else []:
            at = {k: x for k in ("still", "then", "live") if isinstance(c, dict) and isinstance(x := c.get(k), str)}
            if unset := {name for x in at.values() for name in _REF.findall(x) if not os.environ.get(name)}:
                log.warning("the camera %s is left out: %s is not set", c.get("name"), ", ".join(sorted(unset)))
                continue
            kept.append(c | {k: _REF.sub(lambda m: os.environ[m[1]], x) for k, x in at.items()} if at else c)
        return kept if isinstance(v, list) else v

    @field_validator("cameras")
    @classmethod
    def _one_each(cls, v: list[Camera]) -> list[Camera]:
        if len({c.name for c in v}) != len(v):
            raise ValueError("two cameras have the same name")
        return v

    @field_validator("site")
    @classmethod
    def _site(cls, v: str) -> str:
        if not _TOKEN.match(v):
            raise ValueError(f"{v!r} must be lowercase letters, digits, '-' or '_'")
        return v


ENV = {"CONN_SITE": ("site",), "CONN_TOKEN": ("http", "token"), "CONN_PORT": ("http", "port"), "CONN_VIEWER": ("viewer",),
       "CONN_MENU": ("menu",), "CONN_GRAFANA": ("grafana", "url"), "CONN_CONSOLE_SIGN_IN": ("http", "console_sign_in")}


def load_config(path: str | Path | None = None, **overrides: Any) -> Config:
    """Read ``path`` (or ``$CONN_CONFIG``), then ``CONN_*`` variables, then ``overrides``."""
    named = "--config" if path else "$CONN_CONFIG"
    path = path or os.environ.get("CONN_CONFIG")
    raw: dict[str, Any] = {}
    if path:
        if not Path(path).exists() or Path(path).is_dir():  # on its defaults it would run without the token the file asks for
            raise ValueError(
                f"{named} names a config file that isn't there: {path}. Correct the path, or leave {named} empty "
                "to run without a file"
            )
        raw = yaml.safe_load(Path(path).read_text()) or {}
    for var, keys in ENV.items():
        if var in os.environ:
            if keys == ("http", "token") and not os.environ[var]:
                continue  # empty is the same as unset: it must not turn off the token the file asks for
            if keys == ("grafana", "url") and not os.environ[var]:
                raw.pop("grafana", None)  # empty turns the charts off
                continue
            node = raw
            for k in keys[:-1]:
                node = node.setdefault(k, {})
            node[keys[-1]] = os.environ[var]
    raw.update({k: v for k, v in overrides.items() if v is not None})
    return Config.model_validate(raw)
